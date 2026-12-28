"""Orphans: code nothing reaches, across every layer, each with a confidence.

    high   nothing references it at all (no import, no call, no render, no
           mention of its name anywhere else)
    low    nothing reaches it through a path the atlas can follow, but something
           dynamic could (a registry, a dynamic import, a string, an outside
           caller like an agent client or a federating server)

Tests, stories and scripts count as references only when asked
(include_tests). Each orphan carries the last commit that touched its file
(git), when there's history: an old orphan is likely dead, a new one is
probably mid-build.
"""
from __future__ import annotations

import os
import re
import subprocess
from collections import defaultdict
from pathlib import Path

ENTRY_NAMES = re.compile(r"(^|/)(main|index|server|app|entry|client-entry|manifest|sw|worker|service-worker|cli)\.(t|j)sx?$")
OUTSIDE_PATHS = re.compile(r"/(inbox|outbox|\.well-known|webhook|callback|health|healthz|metrics|nodeinfo|users/:|actor|followers|following|oauth|sso|mcp)\b")


def git_dates(root: Path) -> dict[str, str]:
    """rel path -> date (YYYY-MM-DD) of the last commit that touched it."""
    try:
        top = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"], capture_output=True,
                             text=True, timeout=10)
        if top.returncode != 0:
            return {}
        r = subprocess.run(["git", "-C", str(root), "log", "--format=@%cs", "--name-only", "--no-renames",
                            "--", "."], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return {}
    base = Path(top.stdout.strip())
    try:
        prefix = Path(root).resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        prefix = ""
    out: dict[str, str] = {}
    date = ""
    for line in r.stdout.splitlines():
        if line.startswith("@"):
            date = line[1:]
        elif line.strip():
            p = line.strip()
            if prefix and prefix != ".":
                if not p.startswith(prefix + "/"):
                    continue
                p = p[len(prefix) + 1:]
            out.setdefault(p, date)
    return out


def _py_paths(root: Path) -> tuple[list[str], list[str]]:
    """Route-like strings in Python files (an agent client calling the API counts as a
    caller), and the base paths they're joined to (`BASE = "/plugins/plans"`)."""
    from ..library.core import IGNORE_DIRS
    out = []
    bases = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS and not d.startswith(".") and d not in ("build",)]
        for f in filenames:
            if not f.endswith(".py"):
                continue
            try:
                text = (Path(dirpath) / f).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for mt in re.finditer(r"""f?(['"])([^'"\n]{0,200})\1""", text):
                for pm in re.finditer(r"(/[A-Za-z0-9_{}:.-]+)+", mt.group(2)):
                    out.append(re.sub(r"\{[^}]*\}", ":p", pm.group(0)))
            bases += re.findall(r"""^[A-Z_]+\s*=\s*['"](/[A-Za-z0-9_/.-]+)['"]""", text, re.M)
    return out, bases


def compute(atlas, include_tests_facts: dict | None = None, dates: dict | None = None) -> list[dict]:
    """Every orphan the atlas can see. atlas is a linked link.Atlas."""
    from .link import _seg_match, _segs, _walk
    facts = atlas.facts
    nodes = atlas.nodes
    inc = defaultdict(list)
    outg = defaultdict(list)
    for e in atlas.edges:
        inc[e["to"]].append(e)
        outg[e["from"]].append(e)
    extra = include_tests_facts or {}
    allfacts = dict(facts)
    allfacts.update(extra)
    res = atlas.res

    # ---- the file import graph, and which names each file's importers use
    imported_by: dict[str, set] = defaultdict(set)
    names_used: dict[str, set] = defaultdict(set)
    dyn_imported: set[str] = set()
    mentioned: dict[str, int] = defaultdict(int)   # a token in any string or import, anywhere
    all_tokens: set[str] = set()
    for rel, fx in allfacts.items():
        if fx.get("css"):
            for spec in fx.get("css_imports", []):
                t = res.resolve(rel, spec if spec.startswith(".") else "./" + spec)
                if t:
                    imported_by[t].add(rel)
            continue
        for local, (spec, imported) in fx["imports"].items():
            t = res.resolve(rel, spec)
            if t:
                imported_by[t].add(rel)
                names_used[t].add(imported)
                if imported == "*":
                    names_used[t].add("*")
        for spec in fx.get("side_imports", []):
            t = res.resolve(rel, spec)
            if t:
                imported_by[t].add(rel)
        for spec in fx.get("dyn_imports", []):
            t = res.resolve(rel, spec)
            if t:
                imported_by[t].add(rel)
                dyn_imported.add(t)
                names_used[t].add("*")
        for spec, imported, exported in fx["reexports"]:
            t = res.resolve(rel, spec)
            if t:
                imported_by[t].add(rel)
                names_used[t].add(imported)
        for tok in fx.get("strings", []):
            all_tokens.add(tok)
    # index.html and package.json entries
    entries: set[str] = set()
    for name, (d, pj) in res.pkgs.items():
        base = d + "/" if d else ""
        for k in ("main", "module", "source", "bin", "types"):
            v = pj.get(k)
            vals = v.values() if isinstance(v, dict) else [v]
            for x in vals:
                if isinstance(x, str):
                    entries.add((base + x.lstrip("./")).replace("dist/", "src/").rsplit(".", 1)[0])
        # "dump:i18n": "tsx src/scripts/dump-ui-translations.ts": a script is an entry point
        for cmd in (pj.get("scripts") or {}).values():
            if isinstance(cmd, str):
                for x in re.findall(r"(?:^|\s)(?:\./)?([\w./-]+\.(?:[cm]?[jt]sx?))\b", cmd):
                    entries.add((base + x.lstrip("./")).rsplit(".", 1)[0])
        ex = pj.get("exports")
        if isinstance(ex, dict):
            for v in ex.values():
                if isinstance(v, dict):
                    v = v.get("import") or v.get("default")
                if isinstance(v, str):
                    entries.add((base + v.lstrip("./")).rsplit(".", 1)[0])
    for dirpath, dirnames, filenames in os.walk(atlas.root):
        dirnames[:] = [d for d in dirnames if d not in ("node_modules", "dist", ".git", "build")]
        for f in filenames:
            if f == "index.html":
                try:
                    html = (Path(dirpath) / f).read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                for src in re.findall(r"""(?:src|href)=["']([^"']+\.(?:tsx?|jsx?|css))["']""", html):
                    p = (Path(dirpath) / src.lstrip("/")).resolve()
                    try:
                        entries.add(p.relative_to(atlas.root.resolve()).as_posix().rsplit(".", 1)[0])
                    except ValueError:
                        pass

    def is_entry(rel: str) -> bool:
        return rel.rsplit(".", 1)[0] in entries or bool(ENTRY_NAMES.search(rel))

    stem_mentions = defaultdict(int)
    for tok in all_tokens:
        stem_mentions[tok] += 1

    out: list[dict] = []

    def add(cat, name, rel, line, conf, why):
        out.append({"category": cat, "name": name, "file": rel, "line": line, "confidence": conf, "why": why,
                    "touched": (dates or {}).get(rel)})

    def incoming(nid, kinds):
        return [e for e in inc.get(nid, []) if e["kind"] in kinds]

    # ---- whole files nothing imports
    for rel, fx in facts.items():
        if rel in imported_by or is_entry(rel):
            continue
        stem = Path(rel).stem
        if fx.get("css"):
            add("stylesheet", Path(rel).name, rel, 1, "high" if stem not in all_tokens else "low",
                "no import, @import or <link> reaches it")
            continue
        regd = fx.get("registries") or fx.get("plugin")
        conf = "low" if (stem in all_tokens or regd or fx["routes"]) else "high"
        why = "no file imports it"
        if regd:
            why += "; it registers itself (a registry or plugin), so a loader may pick it up"
        elif stem in all_tokens:
            why += f"; its name '{stem}' appears in a string somewhere (a dynamic load?)"
        add("file", Path(rel).name, rel, 1, conf, why)
    orphan_files = {o["file"] for o in out if o["category"] == "file"}

    # ---- exports never imported (in files that are imported: otherwise the file is the orphan)
    for rel, fx in facts.items():
        if fx.get("css") or rel in orphan_files or is_entry(rel):
            continue
        used = names_used.get(rel, set())
        if "*" in used:
            continue
        for pub, local in fx["exports"].items():
            if pub in used or pub == "default" and "default" in used:
                continue
            if pub == "default" and rel in dyn_imported:
                continue
            ln = next((f["line"] for f in fx["functions"] if f["name"] == local and f["parent"] is None), 1)
            # used inside its own file is still used, just not as an export
            self_use = (fx.get("name_uses") or {}).get(local, 0) > 1 or \
                any(c["c"].split(".")[0] == local for f in fx["functions"] for c in f["calls"]) or \
                any(el["tag"] == local for f in fx["functions"] for el in _walk(f.get("jsx") or []))
            conf = "low" if self_use or pub in all_tokens else "high"
            why = "exported, never imported" + ("; used inside its own file, so only the export is dead" if self_use else "")
            add("export", pub, rel, ln, conf, why)

    # ---- components never rendered; functions unreachable; API wrappers never called
    page_comps = {e["to"] for e in atlas.edges if e["kind"] == "renders" and e["from"].startswith("page:")}
    for (rel, idx), nid in atlas.fn_ids.items():
        n = nodes[nid]
        f = facts[rel]["functions"][idx]
        if f["parent"] is not None or f["kind"] in ("handler", "inline") or rel in orphan_files:
            continue
        refs = incoming(nid, {"calls", "prop", "triggers", "renders", "handled_by", "registers", "middleware", "refs"})
        if refs or nid in page_comps:
            continue
        if f["name"] in (facts[rel].get("registered_refs") or ()):
            continue  # handed to a registry (registerEmbed({ Preview: X })): the registry renders it
        name = f["name"]
        exported = name in facts[rel]["exports"].values()
        imported_name = exported and any(name in names_used.get(rel, ()) or "*" in names_used.get(rel, ())
                                         for _ in [0])
        same_file_mentions = sum(1 for g in facts[rel]["functions"] for c in g["calls"] if c["c"].split(".")[-1] == name) + \
            sum(1 for g in facts[rel]["functions"] for el in _walk(g.get("jsx") or []) if el["tag"] == name or
                any(v.strip() == name for v in el["attrs"].values()))
        value_use = name in all_tokens or same_file_mentions or (facts[rel].get("name_uses") or {}).get(name, 0) > 1 or name in (facts[rel].get("default_refs") or []) or \
            any(name in str(r.get("target")) or name in str(r.get("handler")) for r in facts[rel]["registers"] + facts[rel]["routes"]) or \
            any(name == r["comp"][1] for r in facts[rel]["registries"] if r["comp"][0] == "ref")
        hits = [e for e in outg.get(nid, []) if e["kind"] == "hits"]
        if f["kind"] in ("property", "method") and not n.get("component"):
            # a function in an object literal: whatever the object is handed to may call it
            # (drizzle's customType({ dataType() {...} }), a plugin definition, a class's callbacks)
            value_use = True
        if n.get("component"):
            cat = "component"
            why = "never rendered from any page or component"
        elif hits and atlas.side.get(rel) != "server":
            cat = "api-wrapper"
            why = f"calls {hits[0]['to'][3:]} but nothing calls it"
        else:
            cat = "function"
            why = "unreachable: no call, render, route or hook reaches it"
        if imported_name:
            conf = "low"
            why += "; imported by name somewhere (passed as a value?)"
        elif value_use:
            conf = "low"
            why += "; its name is used as a value (a callback or registry entry?)"
        else:
            conf = "high"
        add(cat, name, rel, f["line"], conf, why)

    # ---- pages nothing navigates to
    for pid, p in atlas.pages.items():
        n = nodes[pid]
        if n.get("registry") == "root":
            continue
        if incoming(pid, {"navigates"}):
            continue
        reg = n.get("registry")
        conf = "low" if reg not in ("route",) else "high"
        why = "no navigation call or link opens it" + (f"; the {reg} registry may still list it in its own UI" if conf == "low" else "")
        add("page", n["name"], n.get("file"), n.get("line"), conf, why)

    # ---- endpoints nothing hits
    py_raw, py_bases = _py_paths(atlas.root)
    py = [_segs(p) for p in py_raw] + [_segs(b + p) for b in set(py_bases) for p in py_raw]
    unres = [u["what"].split(" ", 1)[-1] for u in atlas.unresolved["views"]]
    client_paths = [_segs(p) for rel, fx in facts.items() if not fx.get("css") and atlas.side.get(rel) != "server"
                    for p in fx.get("paths", [])]
    client_paths = [c for c in client_paths if sum(1 for x in c if not x.startswith(":")) >= 2]
    for r in atlas.routes:
        if incoming(r["id"], {"hits"}):
            continue
        n = nodes[r["id"]]
        py_hit = any(_seg_match(p, r["segs"]) is not None for p in py)
        partial = any(_seg_match(_segs(u.split("?")[0].replace(":~", ":")), r["segs"]) is not None for u in unres if u.startswith("/"))
        outside = bool(OUTSIDE_PATHS.search(r["path"]))
        segs = r["segs"]
        in_string = any(len(c) <= len(segs) and _seg_match(c, segs[len(segs) - len(c):]) is not None for c in client_paths)
        if py_hit:
            continue  # a Python client calls it: not an orphan
        conf = "low" if (partial or outside or in_string) else "high"
        why = "no client code hits it"
        if in_string:
            why += "; its path appears in a client string outside a fetch (an <img src>, a link, a download?)"
        if outside:
            why += "; looks like it's for outside callers (federation, webhooks, auth flows)"
        if partial:
            why += "; an unresolved client URL could match it"
        add("endpoint", n["name"], n.get("file"), n.get("line"), conf, why)

    # ---- websocket events: emitted, nobody listens; listened for, nobody emits
    for nid, n in nodes.items():
        if not nid.startswith("ws:"):
            continue
        ems = incoming(nid, {"emits"})
        subs = [e for e in outg.get(nid, []) if e["kind"] == "handled_by"]
        if ems and not subs:
            e = ems[0]
            rel = nodes[e["from"]]["file"]
            add("ws-event", n["name"], rel, e.get("line"), "low",
                "emitted, but no handler in this codebase listens (an agent or another client might)")
        elif subs and not ems:
            e = subs[0]
            rel = nodes[e["to"]]["file"]
            lit = n["name"][3:]
            dyn = any(lit in a for r2, fx in facts.items() if atlas.side.get(r2) == "server" and not fx.get("css")
                      for f in fx["functions"] for c in f["calls"] for a in c["a"])
            add("ws-event", n["name"], rel, e.get("line"), "low" if dyn else "high",
                "listened for, but nothing here emits it" + ("; the name appears in server code, built dynamically?" if dyn else ""))

    # ---- CSS classes no code mentions
    for rel, fx in facts.items():
        if not fx.get("css"):
            continue
        for cls, ln in fx["classes"].items():
            if cls in all_tokens:
                continue
            pre = [t for t in all_tokens if t.endswith("-") and cls.startswith(t)]
            dyn = pre or any(cls.startswith(t + "-") for t in all_tokens if len(t) > 3 and "-" in t)
            add("css-class", "." + cls, rel, ln, "low" if dyn else "high",
                "no string in the code mentions it" + ("; a class built from a prefix might" if dyn else ""))
    out.sort(key=lambda o: (o["file"] or "", o["line"] or 0, o["category"]))
    return out


def area(rel: str) -> str:
    parts = (rel or "?").split("/")
    if parts[0] == "packages" and len(parts) > 2:
        if parts[1] == "plugins":
            return "/".join(parts[:3])
        return "/".join(parts[:4]) if len(parts) > 4 else "/".join(parts[:3])
    return "/".join(parts[:2]) if len(parts) > 2 else parts[0]
