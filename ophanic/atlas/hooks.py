"""The atlas at the moments it matters, without anyone asking.

    pre      (PreToolUse on Edit/Write/MultiEdit) the file's blast radius, before
             the edit lands: once per file per session, silent for files the
             atlas doesn't cover, never blocks
    atlas    (UserPromptSubmit) when the prompt says change/rename/refactor/remove/
             migrate/"what uses"/"what breaks": the impact of the symbols it names;
             when it says cleanup/dead code/orphans: the top orphans
    session  (SessionStart) one line, only when the project has an atlas

The atlas builds itself like the library index does: into the cache, refreshed
incrementally on a change prompt, skipped with one line when it would be slow.
Every injection is logged (cache dir, atlas-hooks.log, with the session id), so
a test can measure whether the model then acted on it.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

CHANGE = re.compile(r"\b(chang\w*|renam\w*|refactor\w*|remov\w*|delet\w*|migrat\w*|rewrit\w*|replac\w*|"
                    r"modif\w*|split\w*|extract\w*|move|moving|deprecat\w*|what uses|who uses|what calls|"
                    r"who calls|what breaks|will break|blast radius|impact)\b", re.I)
CLEANUP = re.compile(r"\b(clean ?up|dead code|orphan\w*|unused|prune|cruft|rot)\b", re.I)
SYMBOL = re.compile(r"`([^`]{2,80})`|((?:GET|POST|PUT|PATCH|DELETE)\s+/[\w/:{}.-]+)|(/[a-z][\w-]*(?:/[\w:{}.-]+)+)|"
                    r"\b([A-Z][a-z0-9]+(?:[A-Z][a-z0-9]*)+|[a-z]+(?:[A-Z][a-z0-9]*)+|[a-z]+_[a-z_]+)\b")
MS_PER_FILE = 14.0        # measured on Babelr: 441 files read in ~6 s cold
BUILD_BUDGET_MS = 2500
LOG = "atlas-hooks.log"
SOURCE = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")


def atlas_root(start: Path) -> Path:
    """The project the atlas maps: the nearest .git/config root, or else the outermost
    package.json that declares workspaces (a monorepo's packages have their own)."""
    from ..library.auto import project_root
    root = project_root(start)
    if (root / ".git").exists():
        return root
    for cand in [root, *root.parents]:
        pj = cand / "package.json"
        if pj.is_file():
            try:
                if "workspaces" in json.loads(pj.read_text(encoding="utf-8")):
                    return cand
            except (OSError, ValueError):
                pass
        if (cand / ".git").exists():
            break
    return root


def _root_and_atlas(start: Path):
    from . import find_atlas
    from ..library.auto import project_root
    start = Path(start).resolve()
    d = start if start.is_dir() else start.parent
    top = atlas_root(d)
    for cand in [d, *d.parents]:
        a = find_atlas(cand, exact=True)
        if a:
            return cand, a
        if cand == top:
            break
    return top, None


def _cache(root: Path) -> Path:
    from ..library.auto import cache_dir
    return cache_dir(root)


def log(root: Path, session: str, event: str, text: str, **extra) -> None:
    try:
        d = _cache(root)
        d.mkdir(parents=True, exist_ok=True)
        rec = {"ts": round(time.time(), 3), "session": session or "", "event": event, "text": text}
        rec.update(extra)
        with open(d / LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _seen(root: Path, session: str) -> tuple[Path, set]:
    safe = re.sub(r"[^\w.-]", "_", session or "nosession")[:80]
    p = _cache(root) / "seen" / f"atlas-{safe}.json"
    try:
        return p, set(json.loads(p.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return p, set()


def _save_seen(p: Path, seen: set) -> None:
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(sorted(seen)), encoding="utf-8")
    except OSError:
        pass


def _graph(path: Path):
    from .graph import Graph
    return Graph.load(path)


def impact_line(g, nid: str, verb: str = "Changing") -> str:
    """One compact paragraph: where nid is reached from and what it touches."""
    r = g.impact(nid, up_depth=10, down_depth=5)
    up, down = r["upstream"], r["downstream"]
    els = up.get("element", [])
    pages = up.get("page", [])
    eps = up.get("endpoint", []) + ([nid] if nid.startswith("ep:") else [])
    bits = []
    if els or pages:
        names = ", ".join(g.nodes[e]["name"] for e in els[:3])
        bits.append(f"reached from {len(els)} UI elements on {len(pages)} pages" + (f" ({names}{'…' if len(els) > 3 else ''})" if names else ""))
    if eps and not nid.startswith("ep:"):
        bits.append("via " + ", ".join(g.nodes[e]["name"] for e in eps[:2]) + (f" (+{len(eps) - 2})" if len(eps) > 2 else ""))
    fns = sum(len(v) for k, v in up.items() if "function" in k)
    if fns:
        bits.append(f"{fns} functions upstream")
    stores = sorted({g.nodes[s]["name"] for s in down.get("store", [])})
    evs = sorted({g.nodes[s]["name"] for s in down.get("event", [])})
    touch = []
    if stores:
        touch.append(", ".join(stores[:4]) + ("…" if len(stores) > 4 else ""))
    if evs:
        touch.append(", ".join(evs[:3]))
    if touch:
        bits.append("touches " + " and ".join(touch))
    name = g.label(nid)
    q = g.nodes[nid]["name"] if nid.startswith("ep:") else g.nodes[nid]["name"].split(".")[-1]
    head = f"{verb} {name} ({g.where(nid)})"
    if not bits:
        return f"{head}: nothing in the atlas reaches it or depends on it (an orphan? `ophanic query who-calls {q}`)."
    return f"{head}: " + "; ".join(bits) + f". Run `ophanic query impact \"{q}\"` for the map before you change it."


def pre_edit(data: dict) -> str:
    fp = (data.get("tool_input") or {}).get("file_path") or ""
    if not fp.endswith(SOURCE):
        return ""
    path = Path(fp)
    root, atlas = _root_and_atlas(path.parent if path.parent.exists() else Path(data.get("cwd") or "."))
    if not atlas:
        return ""
    try:
        rel = path.resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return ""
    session = data.get("session_id", "")
    sp, seen = _seen(root, session)
    if rel in seen:
        return ""
    g = _graph(atlas)
    fns = [n for n in g.nodes.values() if n.get("file") == rel and n["kind"] in ("function", "endpoint")]
    if not fns:
        return ""
    # the functions in this file that the most reaches: by in-degree (cheap), top two
    def weight(n):
        return sum(1 for e in g.inc.get(n["id"], []) if e["kind"] in ("calls", "prop", "renders", "hits", "handled_by"))
    eps = [n for n in fns if n["kind"] == "endpoint"]
    ranked = sorted((n for n in fns if n["kind"] == "function" and n.get("fkind") != "handler"), key=lambda n: -weight(n))
    picks = [n for n in ranked if weight(n)][:2] or eps[:1] or ranked[:1]
    lines = [impact_line(g, n["id"], "You're editing") for n in picks]
    others = len([n for n in ranked if weight(n)]) - len(picks)
    if others > 0:
        lines.append(f"({others} more functions in this file are used elsewhere; `ophanic query who-calls NAME` for any of them.)")
    if eps and picks and picks[0]["kind"] != "endpoint":
        lines.append(f"This file also defines {len(eps)} endpoints (" + ", ".join(e["name"] for e in eps[:3]) + ("…" if len(eps) > 3 else "") + ").")
    seen.add(rel)
    _save_seen(sp, seen)
    text = "\n".join(lines)
    log(root, session, "pre", text, file=rel, symbols=[n["id"] for n in picks])
    return text


def symbols_in(prompt: str) -> list[str]:
    out = []
    for mt in SYMBOL.finditer(prompt):
        s = next(x for x in mt.groups() if x)
        s = s.strip().rstrip("()")
        if s.lower() in ("the", "a") or len(s) < 3:
            continue
        if s not in out:
            out.append(s)
    return out[:12]


def ensure(root: Path, session: str = "") -> tuple[Path | None, str]:
    """The atlas, built or refreshed if that's cheap; (path or None, status)."""
    from . import atlas_dir, find_atlas, make
    from .build import FACTS_FILE, source_files
    atlas = find_atlas(root, exact=True)
    files = None
    if atlas is not None:
        try:
            mt = atlas.stat().st_mtime
            files = source_files(root)
            stale = any(p.stat().st_mtime > mt for p in files)
        except OSError:
            stale = False
        if not stale:
            return atlas, "fresh"
        out = atlas.parent
        if (out / FACTS_FILE).is_file():
            make(root, out, update=True, drawings=False)
            return atlas, "updated"
        return atlas, "stale"
    files = files if files is not None else source_files(root)
    if not files:
        return None, "none"
    if len(files) * MS_PER_FILE > BUILD_BUDGET_MS:
        return None, f"too_big:{len(files)}"
    out = atlas_dir(root, auto=True)
    make(root, out, update=True, drawings=False)
    return out / "atlas.json", "built"


def prompt(data: dict) -> str:
    text = data.get("prompt") or ""
    change, cleanup = CHANGE.search(text), CLEANUP.search(text)
    if not (change or cleanup):
        return ""
    root = atlas_root(Path(data.get("cwd") or "."))
    session = data.get("session_id", "")
    try:
        atlas, status = ensure(root, session)
    except Exception:  # noqa: BLE001
        atlas, status = None, "error"
    if atlas is None:
        if status.startswith("too_big"):
            n = status.split(":")[1]
            msg = (f"This project has no Ophanic atlas yet ({n} files is too many to map on a prompt): run "
                   f"/ophanic:atlas once (about {int(int(n) * MS_PER_FILE / 1000) + 1}s) to get impact maps before changing shared code.")
            log(root, session, "prompt", msg, status=status)
            return msg
        return ""
    g = _graph(atlas)
    out = []
    used = []
    if change:
        for s in symbols_in(text):
            hits = g.find(s)
            if not hits:
                continue
            nid = hits[0]
            if nid in used:
                continue
            used.append(nid)
            out.append(impact_line(g, nid))
            if len(used) >= 3:
                break
    if cleanup:
        orph = [o for o in g.data.get("orphans") or [] if o["confidence"] == "high"]
        if orph:
            from collections import Counter
            c = Counter(o["category"] for o in orph)
            oldest = sorted((o for o in orph if o.get("touched")), key=lambda o: o["touched"])[:5]
            out.append(f"The atlas sees {len(orph)} high-confidence orphans (" + ", ".join(f"{v} {k}" for k, v in c.most_common(5))
                       + "). Oldest: " + "; ".join(f"{o['name']} ({o['file']}:{o['line']}, {o['touched']})" for o in oldest)
                       + ". `ophanic query orphans` for the map by area; check each by hand before deleting (outside callers can't be seen).")
    if not out:
        return ""
    msg = "\n".join(out)
    log(root, session, "prompt", msg, symbols=used, status=status)
    return msg


def session(data: dict) -> str:
    root, atlas = _root_and_atlas(Path(data.get("cwd") or "."))
    if not atlas:
        return ""
    try:
        summ = json.loads((atlas.parent / "summary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        summ = None
    if summ:
        line = (f"This project has an Ophanic atlas ({summ['pages']} pages, {summ['endpoints']} endpoints, "
                f"{summ['functions']} functions): ask `ophanic query impact X` before changing shared code, "
                f"`ophanic atlas trace X` to follow a signal end to end.")
        if summ.get("tables"):
            line += (f" It knows {summ['tables']} database tables: `ophanic query impact TABLE` says which rows a delete "
                     f"kills, empties, blocks or strands and what code uses each table; `ophanic query relations` lists "
                     f"links between tables that no foreign key declares.")
    else:
        line = ("This project has an Ophanic atlas: ask `ophanic query impact X` before changing shared code, "
                "`ophanic atlas trace X` to follow a signal end to end.")
    log(root, data.get("session_id", ""), "session", line)
    return line


def context(event: str, data: dict) -> str:
    try:
        if event == "pre":
            return pre_edit(data)
        if event == "atlas":
            return prompt(data)
        if event == "session":
            return session(data)
    except Exception:  # noqa: BLE001  a hook never breaks a session
        return ""
    return ""
