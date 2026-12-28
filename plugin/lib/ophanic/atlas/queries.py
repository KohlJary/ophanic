"""`ophanic atlas query`: questions about the atlas, each answered as an Ophanic
drawing of just that subgraph (or --json).

    impact X       everything upstream that reaches X (back to the elements and
                   pages) and everything downstream it touches: what breaks if X changes
                   (for a table, or table.column: which rows die, empty or block when a
                   row is deleted, and the code that reads them)
    relations [T]  one table and its neighbours by key; with no table, every table and the
                   columns that act like keys but aren't declared
    who-calls X    the functions and elements that call X
    who-hits EP    the client code (and the elements, pages) that hit an endpoint
    what-does X    X's whole chain, like trace, for any node
    path A B       the shortest signal path between two nodes
    orphans        code nothing reaches, every layer, with confidence and age
    dupes-flow     endpoints/handlers whose call trees are near-identical
    hotspots       functions on the most signal paths (where a change ripples furthest)
    layer-leaks    UI touching the store, plugins reaching into server internals, cycles

Every finding is a report with evidence, never applied.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .graph import Graph, render_trace
from .orphans import area
from .render import Outline, ep_ref, page_ref, q, short
from .schema import fallout, split_column, undeclared

CAP = 12


def _items(g: Graph, ids: list[str], cap: int = CAP) -> list[str]:
    out = [f"{g.label(i)} · {g.where(i)}" if g.where(i) else g.label(i) for i in ids[:cap]]
    if len(ids) > cap:
        out.append(f"+{len(ids) - cap} more (--json for all)")
    return out


def _group_order(k: str) -> int:
    order = ["page", "element", "component", "client function", "shared function", "endpoint", "server function",
             "store", "event", "listener"]
    return order.index(k) if k in order else 99


def _section(o: Outline, g: Graph, title: str, groups: dict, depth: int):
    total = sum(len(v) for v in groups.values())
    o.box(depth, q(f"{title} · {total}"))
    for k in sorted(groups, key=_group_order):
        ids = groups[k]
        if not ids:
            continue
        if k == "page":
            o.grid(depth + 1, q(f"pages · {len(ids)}"), [(page_ref(g, p), [], True) for p in ids[:CAP]]
                   + ([(q(f"+{len(ids) - CAP} more"), [], False)] if len(ids) > CAP else []))
        elif k == "endpoint":
            o.grid(depth + 1, q(f"endpoints · {len(ids)}"), [(ep_ref(e), [g.nodes[e]["name"]], True) for e in ids[:CAP]]
                   + ([(q(f"+{len(ids) - CAP} more"), [], False)] if len(ids) > CAP else []))
        else:
            o.box(depth + 1, q(f"{k}s · {len(ids)}"), _items(g, ids))


def resolve(g: Graph, query: str) -> str | None:
    hits = g.find(query)
    return hits[0] if hits else None


def _tname(g: Graph, tid: str) -> str:
    return g.nodes[tid]["name"].removeprefix("db ")


def _rel_line(g: Graph, r: dict) -> str:
    return f"{_tname(g, r['table'])}.{r['col']} → {_tname(g, r['to'])}.{r['to_col']} · {r['where']}"


def _ghost_line(g: Graph, u: dict) -> str:
    left = f"{_tname(g, u['table'])}.{u['col']}"
    if u["why"] == "unknown":
        return f"{left} → ? · {u['where']}"
    how = {"compared": "compared at ", "shared": "same value at "}.get(u["why"])
    how = how + u["at"][0] + (f" +{len(u['at']) - 1}" if len(u["at"]) > 1 else "") if how else "by name only"
    return f"{left} → {_tname(g, u['to'])}.{u['to_col']} · {how}"


_OPS = ["delete", "insert", "update", "select", "join"]


def _op_order(op: str) -> tuple[int, str]:
    return (_OPS.index(op) if op in _OPS else len(_OPS), op)


def _touchers(g: Graph, tid: str) -> dict[str, list[str]]:
    by = defaultdict(set)
    for e in g.inc.get(tid, []):
        if e["kind"] == "touches":
            by[e.get("op") or "touch"].add(e["from"])
    return {k: sorted(v) for k, v in by.items()}


def _lines(items: list[str], cap: int = 30) -> list[str]:
    return items[:cap] + ([f"+{len(items) - cap} more (--json for all)"] if len(items) > cap else [])


def impact_table(g: Graph, tid: str, col: str | None) -> tuple[dict, str]:
    """A table's impact: the delete, followed through the keys, then the code on every table it hits."""
    fall = fallout(g, tid, col)
    ghosts = [u for u in undeclared(g) if u["to"] in [tid, *fall["dead"]]]
    hit = list(dict.fromkeys([tid, *fall["dead"], *(r["table"] for r in fall["nulled"])]))
    code, ups = {}, defaultdict(set)
    for t in hit:
        code[t] = _touchers(g, t)
        for k, ids in g.impact(t)["upstream"].items():
            if k in ("page", "endpoint", "element"):
                ups[k].update(ids)
    name = _tname(g, tid) + (f".{col}" if col else "")
    o = Outline(f"Impact of {name} · {g.where(tid)}")
    if fall["blocked"]:
        head = f"deleting a row FAILS while any of {len(fall['blocked'])} keys still point at it or at rows it cascades to"
    else:
        head = "deleting a row goes through"
    o.box(0, "Impact", [head, f"when it does: rows die in {len(fall['dead'])} tables, {len(fall['nulled'])} columns go null, "
                              f"{len(ghosts)} undeclared links may be left dangling"])
    o.box(1, q(f"blocks the delete · {len(fall['blocked'])}"), _lines([_rel_line(g, r) + (" · unless that row dies too" if r["may_clear"] else "")
                                                                       for r in fall["blocked"]]) or ["nothing"])
    levels = defaultdict(list)
    for r in fall["cascade"]:
        levels[r["depth"]].append(r)
    for d in sorted(levels):
        o.box(1, q(f"dies with it · step {d} · {len(levels[d])}"), _lines([_rel_line(g, r) for r in levels[d]]))
    if fall["nulled"]:
        o.box(1, q(f"goes null · {len(fall['nulled'])}"),
              _lines([_rel_line(g, r) + (" · but NOT NULL" if _col(g, r)["req"] else "") for r in fall["nulled"]]))
    if ghosts:
        o.box(1, q(f"left dangling: no key declared · {len(ghosts)}"), _lines([_ghost_line(g, u) for u in ghosts]))
    o.box(1, q("code on these tables"))
    for t in hit:
        ops = code[t]
        if not ops:
            continue
        o.box(2, q(_tname(g, t)), _lines([f"{op}: {g.label(f)} · {g.where(f)}" for op in sorted(ops, key=_op_order) for f in ops[op]],
                                         CAP if t != tid else 30))
    for k, title in (("endpoint", "endpoints"), ("page", "pages")):
        ids = sorted(ups[k])
        if ids:
            o.box(1, q(f"{title} · {len(ids)}"), _items(g, ids))
    data = {"target": tid, "column": col, "where": g.where(tid), **fall, "undeclared": ghosts, "code": code,
            "upstream": {k: sorted(v) for k, v in ups.items()}}
    return data, o.render()


def _col(g: Graph, r: dict) -> dict:
    c = next(c for c in g.nodes[r["table"]]["columns"] if c["key"] == r["col"])
    return {"req": c.get("req", False)}


def relations(g: Graph, query: str = "") -> tuple[dict, str]:
    tabs = sorted(n for n in g.nodes if "columns" in g.nodes[n])
    if not tabs:
        return {"error": "no table declarations found"}, "relations: no tables found (it reads Drizzle tables and SQL in JS/TS)\n"
    ghosts = undeclared(g)
    if not query:
        keys = [e for e in g.data["edges"] if e["kind"] == "references"]
        into = Counter(e["to"] for e in keys)
        rules = Counter(e["on_delete"] for e in keys)
        o = Outline(f"Tables · {len(tabs)} · {len(keys)} keys")
        o.box(0, "Relations", [f"{len(keys)} declared keys: " + ", ".join(f"{v} {k}" for k, v in rules.most_common()),
                               "one table's neighbours: ophanic query relations TABLE"])
        o.box(1, q("most pointed at"), [f"{_tname(g, t)} · {n} keys" for t, n in into.most_common(8)])
        for why, title in (("compared", "act like keys, not declared (compared in code)"),
                           ("shared", "looked up by the same value as a table's id"), ("named", "look like keys by name only"), ("unknown", "ids that point nowhere we can see")):
            us = [u for u in ghosts if u["why"] == why]
            if us:
                o.box(1, q(f"{title} · {len(us)}"), _lines([_ghost_line(g, u) for u in us], 40))
        return {"tables": tabs, "keys": keys, "undeclared": ghosts}, o.render()
    tid, _ = split_column(g, query)
    if not tid:
        return {"error": f"no table matches {query!r}"}, f"relations {query}: no such table\n"
    out = [e for e in g.out.get(tid, []) if e["kind"] == "references"]
    inc = [e for e in g.inc.get(tid, []) if e["kind"] == "references"]
    o = Outline(f"{_tname(g, tid)} · {g.where(tid)}")

    def group(depth, title, edges, side):
        by = defaultdict(list)
        for e in edges:
            by[e[side]].append(f"{e['col']}" + (f" → {e['to_col']}" if e["to_col"] != "id" else ""))
        o.grid(depth, q(f"{title} · {len(by)}"), [(q(_tname(g, t)), cs, False) for t, cs in sorted(by.items())])
    owners = [e for e in out if e["on_delete"] == "cascade"]
    others = [e for e in out if e["on_delete"] != "cascade"]
    if owners:
        group(0, "belongs to (dies with)", owners, "to")
    if others:
        group(0, "points at", others, "to")
    cols = g.nodes[tid]["columns"]
    o.box(0, q(f"▶ {_tname(g, tid)} · {len(cols)} columns"),
          [c["key"] + f" {c['type']}" + (" key" if c.get("pk") else "") + ("" if c.get("req") else " null")
           + (f" → {c['fk']}" if c.get("fk") else "") for c in cols])
    for rule, title in (("cascade", "owns (they die with it)"), ("set null", "let go of (key goes null)"),
                        (None, "blocks its delete")):
        es = [e for e in inc if (e["on_delete"] == rule if rule else e["on_delete"] not in ("cascade", "set null"))]
        if es:
            group(0, title, es, "from")
    near = [u for u in ghosts if tid in (u["table"], u["to"])]
    if near:
        o.box(0, q(f"not declared · {len(near)}"), _lines([_ghost_line(g, u) for u in near]))
    return {"table": tid, "columns": cols, "points_at": out, "pointed_at_by": inc, "undeclared": near}, o.render()


def impact(g: Graph, query: str) -> tuple[dict, str]:
    tid, col = split_column(g, query)
    if tid:
        return impact_table(g, tid, col)
    nid = resolve(g, query)
    if not nid:
        return {"error": f"nothing in the atlas matches {query!r}"}, f"impact {query}: nothing in the atlas matches\n"
    r = g.impact(nid)
    up, down = r["upstream"], r["downstream"]
    o = Outline(f"Impact of {g.label(nid)} · {g.where(nid)}")
    summary = []
    for k in ("page", "element", "endpoint"):
        if up.get(k):
            summary.append(f"{len(up[k])} {k}s")
    o.box(0, "Impact", [f"changing {g.label(nid)} reaches " + (", ".join(summary) or "nothing upstream the atlas can see")
                        + f"; it touches {len(down.get('store', []))} stores and {len(down.get('event', []))} events"])
    _section(o, g, "upstream: what reaches it", up, 1)
    o.box(1, q(f"▶ {g.label(nid)}"), [g.where(nid), g.nodes[nid]["kind"]])
    _section(o, g, "downstream: what it touches", down, 1)
    data = {"target": nid, "label": g.label(nid), "where": g.where(nid),
            "upstream": up, "downstream": down}
    return data, o.render()


def who_calls(g: Graph, query: str) -> tuple[dict, str]:
    nid = resolve(g, query)
    if not nid:
        return {"error": f"nothing matches {query!r}"}, f"who-calls {query}: nothing in the atlas matches\n"
    callers = defaultdict(list)
    for e in g.inc.get(nid, []):
        if e["kind"] in ("calls", "prop", "triggers", "renders", "hits", "handled_by", "navigates", "emits", "refs", "middleware"):
            callers[e["kind"]].append(e["from"])
    o = Outline(f"Who calls {g.label(nid)} · {g.where(nid)}")
    o.box(0, q(f"▶ {g.label(nid)}"), [g.where(nid)])
    for k, ids in sorted(callers.items()):
        o.box(1, q(f"{k} · {len(ids)}"), _items(g, sorted(set(ids)), 30))
    if not callers:
        o.box(1, q("nothing the atlas can see calls it (try: query orphans)"))
    return {"target": nid, "callers": {k: sorted(set(v)) for k, v in callers.items()}}, o.render()


def who_hits(g: Graph, query: str) -> tuple[dict, str]:
    cands = g.find(query, kinds={"endpoint"})
    if not cands:
        return {"error": f"no endpoint matches {query!r}"}, f"who-hits {query}: no endpoint matches\n"
    ep = cands[0]
    fns = sorted({e["from"] for e in g.inc.get(ep, []) if e["kind"] == "hits"})
    els, pages = set(), set()
    for f in fns:
        u = g.up(f, 8, kinds={"calls", "prop", "triggers"}, via_component=False)
        for x in u:
            if x.startswith("el:"):
                els.add(x)
                for p in g.nodes.get(g.nodes[x].get("owner"), {}).get("pages", []):
                    pages.add(p)
    o = Outline(f"Who hits {g.nodes[ep]['name']}")
    o.box(0, ep_ref(ep), [g.nodes[ep]["name"], g.where(ep)])
    o.box(1, q(f"client functions · {len(fns)}"), _items(g, fns, 30))
    o.box(1, q(f"elements · {len(els)}"), _items(g, sorted(els), 30))
    if pages:
        o.grid(1, q(f"pages · {len(pages)}"), [(page_ref(g, p), [], True) for p in sorted(pages)[:CAP]])
    return {"endpoint": ep, "functions": fns, "elements": sorted(els), "pages": sorted(pages)}, o.render()


def what_does(g: Graph, query: str) -> tuple[dict, str]:
    chains = g.trace(query, limit=3)
    return {"query": query, "chains": chains}, render_trace(g, chains, query)


def path(g: Graph, a: str, b: str) -> tuple[dict, str]:
    na, nb = resolve(g, a), resolve(g, b)
    if not na or not nb:
        miss = a if not na else b
        return {"error": f"nothing matches {miss!r}"}, f"path: nothing in the atlas matches {miss!r}\n"
    p = g.path(na, nb)
    if not p:
        return {"from": na, "to": nb, "path": None}, f"path {a} → {b}: no connection in the atlas\n"
    o = Outline(f"Path {g.label(na)} → {g.label(nb)} · {len(p) - 1} hops")
    o.box(0, "Path", [f"{len(p) - 1} hops"])
    for i, x in enumerate(p):
        e = g.edge_between(p[i - 1], x) if i else None
        how = ""
        if e:
            how = ("← " if e.get("reverse") else "") + e["kind"] + (f" {e.get('prop')}" if e.get("prop") else "")
        o.box(1, q(f"{i}. {g.label(x)}"), ([how] if how else []) + ([g.where(x)] if g.where(x) else []))
    return {"from": na, "to": nb, "path": p}, o.render()


# ---- refactor finders -------------------------------------------------------------

def _blast(g: Graph, nid: str) -> dict:
    r = g.impact(nid, up_depth=8, down_depth=2)
    up = r["upstream"]
    return {k: len(up.get(k, [])) for k in ("page", "element", "endpoint")} | {
        "functions": sum(len(v) for k, v in up.items() if "function" in k)}


def _blast_text(b: dict) -> str:
    return (f"blast radius: {b.get('page', 0)} pages, {b.get('element', 0)} elements, "
            f"{b.get('endpoint', 0)} endpoints, {b.get('functions', 0)} functions upstream")


def orphans(g: Graph, conf: str | None = None, category: str | None = None) -> tuple[dict, str]:
    items = g.data.get("orphans") or []
    if conf:
        items = [o for o in items if o["confidence"] == conf]
    if category:
        items = [o for o in items if o["category"] == category]
    by_area = defaultdict(list)
    for it in items:
        by_area[area(it["file"])].append(it)
    counts = Counter(o["category"] for o in items)
    hi = sum(1 for o in items if o["confidence"] == "high")
    o = Outline(f"Orphans · {len(items)} ({hi} high confidence) · grouped by area")
    o.box(0, "Orphans", [", ".join(f"{v} {k}" for k, v in counts.most_common()),
                         "high: nothing references it · low: only something dynamic could · date: last commit to the file"])
    for a in sorted(by_area, key=lambda a: -len(by_area[a])):
        its = by_area[a]
        h = sum(1 for x in its if x["confidence"] == "high")
        cats = defaultdict(list)
        for it in its:
            cats[it["category"]].append(it)
        boxes = []
        for c in sorted(cats, key=lambda c: -len(cats[c])):
            lines = []
            for it in sorted(cats[c], key=lambda x: (x["confidence"] != "high", x["touched"] or "", x["name"]))[:8]:
                lines.append(f"{it['name']} {short(it['file'])}:{it['line']} {it['confidence']}"
                             + (f" {it['touched']}" if it.get("touched") else ""))
            if len(cats[c]) > 8:
                lines.append(f"+{len(cats[c]) - 8} more")
            boxes.append((q(f"{c} · {len(cats[c])}"), lines, False))
        o.grid(1, q(f"{a} · {len(its)} ({h} high)"), boxes)
    return {"orphans": items, "by_area": {a: len(v) for a, v in by_area.items()}}, o.render()


def _signature(g: Graph, fn: str, depth: int = 3) -> Counter:
    sig = Counter()
    seen = {fn}
    frontier = [fn]
    for _ in range(depth):
        nxt = []
        for f in frontier:
            for e in g.out.get(f, []):
                t = e["to"]
                if e["kind"] in ("touches", "emits"):
                    sig[f"{e['kind']}:{e.get('op', '')}:{g.nodes[t]['name']}"] += 1
                elif e["kind"] in ("calls",) and t not in seen:
                    seen.add(t)
                    sig["call:" + g.nodes[t]["name"].split(".")[-1]] += 1
                    nxt.append(t)
        frontier = nxt
    return sig


def dupes_flow(g: Graph, bar: float = 0.8, limit: int = 15) -> tuple[dict, str]:
    handlers = []
    for n in g.nodes.values():
        if n["kind"] == "endpoint":
            h = g._handler(n["id"])
            if h:
                handlers.append((n["id"], h))
    sigs = [(ep, h, _signature(g, h)) for ep, h in handlers]
    sigs = [s for s in sigs if sum(s[2].values()) >= 4]

    def direct(h):
        return {e["to"] for e in g.out.get(h, []) if e["kind"] in ("calls", "touches", "emits")}
    pairs = []
    for i in range(len(sigs)):
        a = sigs[i]
        ka = set(a[2])
        for j in range(i + 1, len(sigs)):
            b = sigs[j]
            if a[1] == b[1]:
                continue
            kb = set(b[2])
            inter = ka & kb
            if len(inter) < 3:
                continue
            sim = len(inter) / len(ka | kb)
            da, db_ = direct(a[1]), direct(b[1])
            if len(da) == 1 and da == db_:
                continue  # both handlers are one call to the same helper: already factored
            if sim >= bar:
                pairs.append((sim, a, b, inter))
    pairs.sort(key=lambda x: (-x[0], x[1][0]))
    findings = []
    for sim, a, b, inter in pairs[:limit]:
        shared = sorted(inter)
        blast = _blast(g, a[0])
        bb = _blast(g, b[0])
        findings.append({"kind": "dupes-flow", "a": a[0], "b": b[0], "a_handler": a[1], "b_handler": b[1],
                         "similarity": round(sim, 2), "shared": shared,
                         "suggest": f"extract the shared steps of {g.nodes[a[0]]['name']} and {g.nodes[b[0]]['name']} into one helper both call",
                         "blast": {k: blast.get(k, 0) + bb.get(k, 0) for k in blast}})
    o = Outline(f"Near-identical flows · {len(findings)} pairs (call trees ≥ {int(bar * 100)}% alike)")
    o.box(0, "DupesFlow", ["pairs of endpoints whose handlers call the same things and touch the same stores"])
    for f in findings:
        o.box(1, q(f"{int(f['similarity'] * 100)}% · {g.nodes[f['a']]['name']} ≈ {g.nodes[f['b']]['name']}"),
              [f"{g.where(f['a_handler'])} / {g.where(f['b_handler'])}",
               "shared: " + ", ".join(s.split(":", 1)[1] if s.startswith("call:") else s.replace("touches:", "").replace("emits::", "")
                                      for s in f["shared"][:8]) + ("…" if len(f["shared"]) > 8 else ""),
               "suggest: " + f["suggest"], _blast_text(f["blast"])])
    if not findings:
        o.box(1, q("no near-identical pairs at this bar"))
    return {"findings": findings}, o.render()


def hotspots(g: Graph, limit: int = 15) -> tuple[dict, str]:
    indeg = Counter()
    for e in g.data["edges"]:
        if e["kind"] in ("calls", "prop"):
            indeg[e["to"]] += 1
    cands = [n for n, d in indeg.items() if d >= 2 and g.nodes.get(n, {}).get("kind") == "function"]
    scored = []
    for nid in cands:
        up = g.up(nid, 10, via_component=False)
        els = sum(1 for x in up if x.startswith("el:"))
        eps = sum(1 for x in up if x.startswith("ep:"))
        callers = sum(1 for x in up if x.startswith("fn:"))
        down = g.down(nid, 5, kinds={"calls", "touches", "emits"})
        stores = sum(1 for x in down if x.startswith(("store:", "ws:")))
        score = (els + eps * 2 + callers) * (1 + stores)
        if score:
            scored.append((score, nid, els, eps, callers, stores))
    scored.sort(key=lambda x: (-x[0], x[1]))
    findings = []
    for score, nid, els, eps, callers, stores in scored[:limit]:
        findings.append({"kind": "hotspot", "id": nid, "label": g.label(nid), "where": g.where(nid), "score": score,
                         "elements": els, "endpoints": eps, "callers": callers, "stores": stores,
                         "suggest": f"put {g.label(nid)} under tests before changing it, and keep its signature stable"
                                    + ("; consider splitting it: it touches many stores" if stores > 6 else "")})
    o = Outline(f"Hotspots · where a change ripples furthest (top {len(findings)})")
    o.box(0, "Hotspots", ["score = (elements + 2×endpoints + callers upstream) × (1 + stores/events downstream)"])
    for f in findings:
        o.box(1, q(f"{f['label']} · score {f['score']}"),
              [f["where"], f"upstream: {f['elements']} elements, {f['endpoints']} endpoints, {f['callers']} functions",
               f"downstream: {f['stores']} stores/events", "suggest: " + f["suggest"]])
    return {"findings": findings}, o.render()


def layer_leaks(g: Graph, limit: int = 40) -> tuple[dict, str]:
    files = g.data.get("files") or {}
    findings = []
    # UI code touching the store directly
    for e in g.data["edges"]:
        if e["kind"] == "touches" and e["to"].startswith("store:db"):
            n = g.nodes.get(e["from"], {})
            if n.get("side") == "client":
                findings.append({"kind": "ui-touches-store", "id": e["from"], "where": g.where(e["from"]),
                                 "evidence": f"{g.label(e['from'])} → {g.label(e['to'])}",
                                 "suggest": "move the store access behind an endpoint"})
    # plugins reaching into server internals; client importing server code; server importing client code
    for rel, f in files.items():
        for t in f.get("imports", []):
            tf = files.get(t, {})
            if f.get("plugin") and not tf.get("plugin") and tf.get("side") == "server" and "/plugin-sdk/" not in t:
                findings.append({"kind": "plugin-reaches-server", "id": rel, "where": rel, "evidence": f"{rel} imports {t}",
                                 "suggest": "expose what the plugin needs through the plugin SDK instead"})
            elif f.get("side") == "client" and tf.get("side") == "server" and not tf.get("plugin"):
                findings.append({"kind": "client-imports-server", "id": rel, "where": rel, "evidence": f"{rel} imports {t}",
                                 "suggest": "move the shared part to a shared package"})
            elif f.get("side") == "server" and tf.get("side") == "client" and not f.get("plugin"):
                findings.append({"kind": "server-imports-client", "id": rel, "where": rel, "evidence": f"{rel} imports {t}",
                                 "suggest": "move the shared part to a shared package"})
    # import cycles (Tarjan)
    index, low, on, stack, sccs = {}, {}, set(), [], []
    counter = [0]
    import sys
    sys.setrecursionlimit(max(10000, sys.getrecursionlimit()))

    def strong(v):
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on.add(v)
        for w in files.get(v, {}).get("imports", []):
            if w not in files:
                continue
            if w not in index:
                strong(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on.discard(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                sccs.append(sorted(comp))
    for v in sorted(files):
        if v not in index:
            strong(v)
    for comp in sorted(sccs, key=len, reverse=True):
        findings.append({"kind": "import-cycle", "id": comp[0], "where": comp[0], "files": comp,
                         "evidence": " ↔ ".join(short(c) for c in comp[:6]) + ("…" if len(comp) > 6 else ""),
                         "suggest": "break the cycle: move what both sides need into a module neither imports back"
                                    " (type-only imports count here too; check before moving)"})
    for f in findings[:limit]:
        nid = f["id"] if f["id"] in g.nodes else None
        f["blast"] = _blast(g, nid) if nid else None
    o = Outline(f"Layer leaks · {len(findings)}")
    o.box(0, "LayerLeaks", ["UI touching the store, plugins reaching into server internals, cross-side imports, import cycles"])
    by = defaultdict(list)
    for f in findings:
        by[f["kind"]].append(f)
    for k, fs in sorted(by.items()):
        o.box(1, q(f"{k} · {len(fs)}"), [f"{x['evidence']} · suggest: {x['suggest']}" for x in fs[:10]]
              + ([f"+{len(fs) - 10} more"] if len(fs) > 10 else []))
    if not findings:
        o.box(1, q("none found"))
    return {"findings": findings}, o.render()


KINDS = {"impact": 1, "relations": 0, "who-calls": 1, "who-hits": 1, "what-does": 1, "path": 2, "orphans": 0, "dead": 0,
         "dupes-flow": 0, "hotspots": 0, "layer-leaks": 0}


def run(g: Graph, kind: str, args: list[str], opts: dict | None = None) -> tuple[dict, str]:
    opts = opts or {}
    if kind == "impact":
        return impact(g, " ".join(args))
    if kind == "relations":
        return relations(g, " ".join(args))
    if kind == "who-calls":
        return who_calls(g, " ".join(args))
    if kind == "who-hits":
        return who_hits(g, " ".join(args))
    if kind == "what-does":
        return what_does(g, " ".join(args))
    if kind == "path":
        return path(g, args[0], args[1])
    if kind in ("orphans", "dead"):
        return orphans(g, opts.get("confidence"), opts.get("category"))
    if kind == "dupes-flow":
        return dupes_flow(g)
    if kind == "hotspots":
        return hotspots(g)
    if kind == "layer-leaks":
        return layer_leaks(g)
    raise ValueError(f"unknown query {kind!r}; one of: {', '.join(KINDS)}")
