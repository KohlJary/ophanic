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


def capped_index(lib: Library, cap: int = INJECT_CAP, prompt: str = "") -> str:
    """The library for the prompt, cut at about cap characters: the building
    blocks first, then the components most related to the prompt (see rank.py),
    saying how many were left out."""
    from .rank import ranked_index
    where = lib.location.parent / LIBRARY_MD if lib.location else LIBRARY_MD
    text, _ = ranked_index(lib.reusable, prompt, cap, str(where))
    return text


def heads_up(lib: Library, root: Path, session: str, prompt: str | None = None) -> str | None:
    """Duplicate groups worth a word, once per session. With a prompt, only the
    groups it's about (a member's name shares a word with it; see rank.related),
    most related first, and nothing when none is: the codebase's old pairs
    aren't news on every prompt. prompt=None keeps the unranked order (strongest
    first), for callers that have no prompt."""
    from .dupes import HEADS_UP_BAR, group_key
    from .rank import related
    groups = [g for g in (lib.dupes or []) if g["confidence"] >= HEADS_UP_BAR
              and g.get("kind", "duplicate") == "duplicate"]  # families never
    by_key = {(c.name, c.path): c for c in lib.components}
    if prompt is not None:
        rel = related(lib.components, prompt)
        def score(g):
            hits = [rel[id(by_key[(m["name"], m["path"])])] for m in g["members"]
                    if (m["name"], m["path"]) in by_key and id(by_key[(m["name"], m["path"])]) in rel]
            return max(hits) if hits else None
        scored = [(score(g), i, g) for i, g in enumerate(groups)]
        groups = [g for s, i, g in sorted((t for t in scored if t[0] is not None),
                                          key=lambda t: (-t[0], t[1]))]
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
            kc = by_key.get((k["name"], k["path"]))
            if kc is not None:
                advice += f": {kc.usage_note()}"
        else:
            advice = "None of them is imported elsewhere, so there's no clear keeper: look before building another"
        lines.append(f"Heads up: these look like the same component built more than once: {names}. "
                     f"{advice}; mention the others to the user if it's relevant.")
        seen.add(group_key(g))
    _save_seen(root, session, seen)
    return "\n".join(lines)


def prompt_context(cwd: Path, session: str = "", budget_ms: float = AUTO_BUDGET_MS, prompt: str = "",
                   cap: int = INJECT_CAP) -> str:
    """The library context for a prompt in cwd, or '' when there's nothing to say.
    All of it (heads-up, reuse line, index) comes in at about cap characters."""
    root = project_root(cwd)
    lib, status, n = ensure(root, budget_ms)
    srcs = " ".join(os.path.relpath(s, root) for s in default_sources(root)) or "."
    if status == "no_ui":
        return ""
    if lib is None:
        return (f"This project's components aren't indexed yet: run /ophanic:library "
                f"(or `ophanic library {srcs}`) once to index {n} files.")
    parts = []
    hu = heads_up(lib, root, session, prompt or None)  # no prompt: no relevance to judge by
    if hu:
        parts.append(hu)
    parts.append(REUSE_LINE)
    room = cap - sum(len(p) + 1 for p in parts)
    parts.append(capped_index(lib, cap=max(600, room), prompt=prompt))
    if status == "too_big":
        parts.append(f"(This index may be stale: {n} files is too many to rescan on every prompt; "
                     f"run /ophanic:library to refresh it.)")
    return "\n".join(parts)


def catch_matches(lib: Library, comps: list, rel: str, bar: float | None = None) -> list[tuple]:
    """For each new component (not already in the library), the existing one it
    looks most like, if that clears the bar: (new, score, existing, why)."""
    from .core import words
    from .dupes import catch_score
    from .dupes import CATCH_BAR
    bar = CATCH_BAR if bar is None else bar
    known = {(c.name, c.path) for c in lib.components}
    matcher = Matcher(lib.components)
    out = []
    for c in comps:
        if (c.name, c.path) in known:
            continue
        cands = []
        for other in lib.components:
            if other.path == rel:
                continue
            if other.contracts and c.name != other.name and \
                    (words(c.name) or [""])[-1] == (words(other.name) or [""])[-1] and \
                    other.path.rsplit("/", 1)[0] != rel.rsplit("/", 1)[0]:
                continue  # a new member of a registered family (one more plugin's Inline), not a copy
            s, why = catch_score(matcher, c, other)
            if s >= bar:
                cands.append((s, other, why))
        if not cands:
            continue
        cands.sort(key=lambda t: -t[0])
        best = cands[0]
        # a parent passes its child's props through (CallView hands voice and
        # onToggleMute to VoiceControls): when the best match renders another
        # candidate, the new one copies the child
        for _ in range(3):
            child = next((t for t in cands if t[1].name in best[1].uses and t[1] is not best[1]
                          and t[0] >= max(bar, CATCH_BAR)), None)
            if child is None:
                break
            best = child
        out.append((c, best[0], best[1], best[2]))
    return out


def post_write_context(file_path: Path, cwd: Path | None = None, text: str | None = None) -> str:
    """After a Write/Edit: if the file defines a new component (exported or
    local) that looks like one the library already has, say so. '' otherwise."""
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
    project = Project([], global_types=False)
    scanner = SCANNERS.get(file_path.suffix)
    try:
        comps = scanner(project, file_path, rel, text)
    except Exception:  # noqa: BLE001
        return ""
    notes = []
    for c, s, other, why in catch_matches(lib, comps, rel):
        local = " (defined in that file, not exported)" if other.export == "local" else ""
        notes.append(f"You just created ◆{c.name}; ◆{other.name} ({other.path}){local} looks like the same "
                     f"thing ({'; '.join(why) or 'similar'}). Reuse it unless there's a reason, and say the "
                     f"reason. To reuse it: {other.usage_note()}.")
    return "\n".join(notes)


def timed(fn, *a, **kw):
    t = time.perf_counter()
    r = fn(*a, **kw)
    return r, (time.perf_counter() - t) * 1000
