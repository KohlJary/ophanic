"""The library without anyone asking for it: where the index lives, when it's
stale, and what the plugin's hooks say.

Where: `layouts/library.json` in the project if it's there (someone ran
`ophanic library`, or the project keeps it in git). Otherwise a cache outside
the repo, `${XDG_CACHE_HOME:-~/.cache}/ophanic/<hash of the project root>/`,
so nothing shows up in git status uninvited. `.ophanic.toml` at the project
root with `library = "repo"` keeps the auto-index in the repo instead
(`ophanic library --keep-in-repo` writes that line).

Stale: a scanned file is newer than the index, or a file was added or removed.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

from .core import (DUPES_MD, LIBRARY_JSON, LIBRARY_MD, SCANNERS, Library, Matcher, load_library, scan,
                   walk, write_library)

CONFIG = ".ophanic.toml"
# Measured on Babelr (133 files, 158 components): about 5.4 ms a file for the
# scan, the import counts and the dupes. The hook scans on its own only when
# the estimate comes in under about two seconds (some 330 files).
MS_PER_FILE = 6.0
AUTO_BUDGET_MS = 2000
INJECT_CAP = 4000
HEADS_UP_MAX = 3
REUSE_LINE = ("These components already exist in this codebase. Reuse them by name (◆Name) and import "
              "from their path; build a new one only when none fits, and say why.")


def project_root(start: Path) -> Path:
    start = Path(start).resolve()
    d = start if start.is_dir() else start.parent
    pkg = None
    for cand in [d, *d.parents]:
        if (cand / ".git").exists() or (cand / CONFIG).is_file():
            return cand
        if pkg is None and (cand / "package.json").is_file():
            pkg = cand
    return pkg or d


def read_config(root: Path) -> dict:
    path = Path(root) / CONFIG
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8")
    try:
        import tomllib
        data = tomllib.loads(text)
    except ImportError:  # Python 3.10: the few keys we use are simple
        data = {}
        for line in text.splitlines():
            mt = re.match(r'\s*(\w+)\s*=\s*(.+?)\s*(#.*)?$', line)
            if mt:
                try:
                    data[mt.group(1)] = json.loads(mt.group(2).replace("'", '"'))
                except ValueError:
                    pass
    except Exception:  # noqa: BLE001  a broken config means defaults
        return {}
    data = data.get("ophanic", data) if isinstance(data.get("ophanic"), dict) else data
    return data


def settings(root: Path) -> dict:
    cfg = read_config(root)
    mode = cfg.get("library", "cache")
    return {
        "mode": mode if mode in ("cache", "repo") else "cache",
        "dir": cfg.get("library_dir", "layouts"),
        "src": cfg.get("library_src"),
    }


def keep_in_repo(root: Path) -> Path:
    """Write `library = "repo"` into .ophanic.toml (adding or replacing the line)."""
    path = Path(root) / CONFIG
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else [
        "# Ophanic settings. library: \"repo\" keeps the component index in layouts/ (in git),",
        "# \"cache\" (the default) keeps it outside the repo.",
    ]
    out, done = [], False
    for line in lines:
        if re.match(r"\s*library\s*=", line):
            out.append('library = "repo"')
            done = True
        else:
            out.append(line)
    if not done:
        out.append('library = "repo"')
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return path


def cache_base() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "ophanic"


def cache_dir(root: Path) -> Path:
    h = hashlib.sha1(str(Path(root).resolve()).encode()).hexdigest()[:16]
    return cache_base() / h


def index_dir(root: Path, cfg: dict | None = None) -> Path:
    cfg = cfg or settings(root)
    repo = Path(root) / cfg["dir"]
    if (repo / LIBRARY_JSON).is_file() or cfg["mode"] == "repo":
        return repo
    return cache_dir(root)


def cached_library_for(start: Path) -> Path | None:
    root = project_root(start)
    p = cache_dir(root) / LIBRARY_JSON
    return p if p.is_file() else None


def default_sources(root: Path, cfg: dict | None = None) -> list[Path]:
    cfg = cfg or settings(root)
    if cfg.get("src"):
        src = cfg["src"]
        return [Path(root) / s for s in ([src] if isinstance(src, str) else src)]
    if (Path(root) / "src").is_dir():
        return [Path(root) / "src"]
    return [Path(root)]


def source_files(root: Path, cfg: dict | None = None) -> list[Path]:
    files: list[Path] = []
    for s in default_sources(root, cfg):
        files += walk(s, tuple(SCANNERS))
    return files


def is_stale(index: Path, files: list[Path], root: Path) -> bool:
    try:
        stamp = index.stat().st_mtime
        data = json.loads(index.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    rels = sorted(Path(os.path.relpath(f.resolve(), Path(root).resolve())).as_posix() for f in files)
    if rels != sorted(data.get("files", [])):
        return True
    for f in files:
        try:
            if f.stat().st_mtime > stamp:
                return True
        except OSError:
            return True
    return False


def build(root: Path, cfg: dict | None = None, out: Path | None = None) -> Library:
    from .dupes import find_dupes
    cfg = cfg or settings(root)
    out = out or index_dir(root, cfg)
    newest = time.time()
    for f in source_files(root, cfg):
        try:
            newest = max(newest, f.stat().st_mtime)
        except OSError:
            pass
    lib = scan(default_sources(root, cfg), root)
    lib.dupes = find_dupes(lib)
    in_repo = Path(out).resolve() != cache_dir(root).resolve()
    write_library(lib, out, dupes_md=in_repo)
    if not in_repo:
        from .dupes import render_markdown
        (Path(out) / DUPES_MD).write_text(render_markdown(lib.dupes), encoding="utf-8")
    # the index is as new as the newest file it read (a clock skew or a file
    # stamped in the future would otherwise keep it stale forever)
    os.utime(Path(out) / LIBRARY_JSON, (newest, newest))
    return lib


def ensure(root: Path, budget_ms: float = AUTO_BUDGET_MS) -> tuple[Library | None, str, int]:
    """(library, status, files): status is fresh, built, too_big or no_ui."""
    cfg = settings(root)
    files = source_files(root, cfg)
    out = index_dir(root, cfg)
    index = out / LIBRARY_JSON
    if not files:
        if index.is_file():
            return load_library(index), "fresh", 0
        return None, "no_ui", 0
    if not is_stale(index, files, root):
        return load_library(index), "fresh", len(files)
    if len(files) * MS_PER_FILE > budget_ms:
        lib = load_library(index) if index.is_file() else None
        return lib, "too_big", len(files)
    return build(root, cfg, out), "built", len(files)


# ---- what the hooks say -------------------------------------------------------

def _seen_path(root: Path, session: str) -> Path:
    safe = re.sub(r"[^\w.-]", "_", session or "nosession")[:80]
    return cache_dir(root) / "seen" / f"{safe}.json"


def _load_seen(root: Path, session: str) -> set[str]:
    try:
        return set(json.loads(_seen_path(root, session).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return set()


def _save_seen(root: Path, session: str, seen: set[str]) -> None:
    p = _seen_path(root, session)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(sorted(seen)), encoding="utf-8")


def compact_line(c) -> str:
    """An index line for the prompt: fewer props and a shorter purpose."""
    where = c.path + (", default" if c.export == "default" else "")
    line = f"◆{c.name} ({where})"
    props = c.props_text(limit=5)
    if props:
        line += f" props: {props}"
    purpose = c.purpose if len(c.purpose) <= 70 else c.purpose[:69].rsplit(" ", 1)[0] + "…"
    return f"{line}: {purpose}" if purpose else line


def capped_index(lib: Library, cap: int = INJECT_CAP) -> str:
    """The library for the prompt, most-imported first (the shared pieces are
    the ones to reuse), cut at about cap characters, saying how many were left out."""
    comps = sorted(lib.components, key=lambda c: (-(c.imported_by or 0), c.name.lower(), c.path))
    out, used = [], 0
    for c in comps:
        ln = compact_line(c)
        if used + len(ln) + 1 > cap:
            break
        out.append(ln)
        used += len(ln) + 1
    dropped = len(comps) - len(out)
    if dropped:
        where = lib.location.parent / LIBRARY_MD if lib.location else LIBRARY_MD
        out.append(f"(+{dropped} more components not shown, the least imported; all of them are in {where})")
    return "\n".join(out)


def heads_up(lib: Library, root: Path, session: str) -> str | None:
    from .dupes import HEADS_UP_BAR, group_key
    groups = [g for g in (lib.dupes or []) if g["confidence"] >= HEADS_UP_BAR
              and g.get("kind", "duplicate") == "duplicate"]  # families never
    seen = _load_seen(root, session)
    fresh = [g for g in groups if group_key(g) not in seen][:HEADS_UP_MAX]
    if not fresh:
        return None
    lines = []
    for g in fresh:
        names = " / ".join(f"◆{m['name']} ({m['path']})" for m in g["members"])
        k = g["keeper"]
        if k["imported_by"]:
            advice = f"Reuse the keeper (◆{k['name']}, imported {k['imported_by']}×)"
        else:
            advice = "None of them is imported elsewhere, so there's no clear keeper: look before building another"
        lines.append(f"Heads up: these look like the same component built more than once: {names}. "
                     f"{advice}; mention the others to the user if it's relevant.")
        seen.add(group_key(g))
    _save_seen(root, session, seen)
    return "\n".join(lines)


def prompt_context(cwd: Path, session: str = "", budget_ms: float = AUTO_BUDGET_MS) -> str:
    """The library context for a UI prompt in cwd, or '' when there's nothing to say."""
    root = project_root(cwd)
    lib, status, n = ensure(root, budget_ms)
    srcs = " ".join(os.path.relpath(s, root) for s in default_sources(root)) or "."
    if status == "no_ui":
        return ""
    if lib is None:
        return (f"This project's components aren't indexed yet: run /ophanic:library "
                f"(or `ophanic library {srcs}`) once to index {n} files.")
    parts = []
    hu = heads_up(lib, root, session)
    if hu:
        parts.append(hu)
    parts.append(REUSE_LINE)
    parts.append(capped_index(lib))
    if status == "too_big":
        parts.append(f"(This index may be stale: {n} files is too many to rescan on every prompt; "
                     f"run /ophanic:library to refresh it.)")
    return "\n".join(parts)


def post_write_context(file_path: Path, cwd: Path | None = None, text: str | None = None) -> str:
    """After a Write/Edit: if the file defines a new component that looks like
    one the library already has, say so. '' otherwise."""
    from .core import words
    from .dupes import HEADS_UP_BAR as HEADS_UP, pair_score
    from .react import Project
    file_path = Path(file_path)
    if not file_path.name.endswith((".tsx", ".jsx")):
        return ""
    root = project_root(file_path)
    idx = index_dir(root) / LIBRARY_JSON
    if not idx.is_file():
        return ""
    lib = load_library(idx)
    if not lib.components:
        return ""
    rel = Path(os.path.relpath(file_path.resolve(), root.resolve())).as_posix()
    known = {(c.name, c.path) for c in lib.components}
    project = Project([], global_types=False)
    scanner = SCANNERS.get(file_path.suffix)
    try:
        comps = scanner(project, file_path, rel, text)
    except Exception:  # noqa: BLE001
        return ""
    matcher = Matcher(lib.components)
    notes = []
    for c in comps:
        if (c.name, c.path) in known:
            continue
        best = None
        for other in lib.components:
            if other.path == rel:
                continue
            if other.contracts and c.name != other.name and \
                    (words(c.name) or [""])[-1] == (words(other.name) or [""])[-1] and \
                    other.path.rsplit("/", 1)[0] != rel.rsplit("/", 1)[0]:
                continue  # a new member of a registered family (one more plugin's Inline), not a copy
            s, why = pair_score(matcher, c, other)
            if s >= HEADS_UP and (best is None or s > best[0]):
                best = (s, other, why)
        if best:
            s, other, why = best
            notes.append(f"You just created ◆{c.name}; ◆{other.name} ({other.path}) looks like the same "
                         f"thing ({'; '.join(why) or 'similar'}). Reuse it unless there's a reason, and say the reason.")
    return "\n".join(notes)


def timed(fn, *a, **kw):
    t = time.perf_counter()
    r = fn(*a, **kw)
    return r, (time.perf_counter() - t) * 1000
