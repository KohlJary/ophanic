"""The atlas as a queryable graph: find nodes, trace one signal end to end,
impact sets, shortest paths. Reads atlas.json; no source needed."""
from __future__ import annotations

import json
import re
from collections import defaultdict, deque
from pathlib import Path

UP_KINDS = {"calls", "prop", "triggers", "contains", "renders", "hits", "handled_by", "navigates"}
DOWN_KINDS = {"calls", "prop", "hits", "handled_by", "touches", "emits", "triggers"}


class Graph:
    def __init__(self, data: dict):
        self.data = data
        self.nodes: dict[str, dict] = {n["id"]: n for n in data["nodes"]}
        self.out: dict[str, list[dict]] = defaultdict(list)
        self.inc: dict[str, list[dict]] = defaultdict(list)
        for e in data["edges"]:
            self.out[e["from"]].append(e)
            self.inc[e["to"]].append(e)

    @classmethod
    def load(cls, path: Path) -> "Graph":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    # ---- naming
    def label(self, nid: str) -> str:
        n = self.nodes.get(nid, {"name": nid, "kind": "?"})
        k = n["kind"]
        if k == "function":
            return n.get("label") or (n["name"] + ("" if n.get("component") else "()"))
        if k == "page":
            return f"{n['name']} ({n.get('registry', 'page')})"
        return n["name"]

    def where(self, nid: str) -> str:
        n = self.nodes.get(nid, {})
        return f"{n['file']}:{n['line']}" if n.get("file") and n.get("line") else (n.get("file") or "")

    def component_of(self, nid: str) -> str | None:
        """The component a function lives in (its outermost function), if that renders JSX."""
        n = self.nodes.get(nid)
        if not n or n["kind"] != "function":
            return None
        top = f"fn:{n['file']}#{n['name'].split('.')[0]}"
        t = self.nodes.get(top)
        return top if t and t.get("component") else None

    # ---- finding
    def find(self, q: str, kinds: set[str] | None = None) -> list[str]:
        """Nodes matching q, best first: an id, `METHOD /path`, a /path, a name, a label."""
        q = q.strip()
        if q in self.nodes:
            return [q]
        out: list[tuple[int, str]] = []
        mt = re.match(r"(?i)(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|ALL)?\s*(/\S*)$", q)
        ql = q.lower()
        for nid, n in self.nodes.items():
            if kinds and n["kind"] not in kinds:
                continue
            score = 0
            if mt and n["kind"] == "endpoint":
                meth, path = (mt.group(1) or "").upper(), mt.group(2)
                if (not meth or n["method"] == meth) and _path_like(path, n["path"]):
                    score = 100 if path == n["path"] else 80
            name = n["name"]
            last = name.split(".")[-1]
            if n["kind"] in ("function", "page", "element", "event", "store"):
                if name == q or n.get("label") == q:
                    score = max(score, 95)
                elif last == q:
                    score = max(score, 90 if n.get("component") or n.get("side") == "server" or "." not in name else 85)
                elif n["kind"] == "page" and (n.get("page_id") == q or name.lower() == ql):
                    score = max(score, 92)
                elif n["kind"] == "element" and ql.replace('"', "") in name.lower().replace('"', ""):
                    score = max(score, 60)
                elif n["kind"] == "event" and ql in name.lower():
                    score = max(score, 70)
                elif last.lower() == ql:
                    score = max(score, 75)
                elif len(q) >= 4 and ql in last.lower() and n["kind"] in ("function", "page"):
                    score = max(score, 40)
            if score:
                if n["kind"] == "function" and n.get("fkind") == "handler":
                    score -= 3
                out.append((score, nid))
        out.sort(key=lambda x: (-x[0], len(x[1]), x[1]))
        return [nid for _, nid in out]

    # ---- reach
    def down(self, start: str, depth: int = 8, kinds=DOWN_KINDS, through_events: bool = True) -> dict[str, tuple[int, str | None]]:
        """Everything reachable from start: node -> (distance, parent)."""
        seen = {start: (0, None)}
        dq = deque([start])
        while dq:
            cur = dq.popleft()
            d = seen[cur][0]
            if d >= depth:
                continue
            for e in self.out.get(cur, []):
                if e["kind"] not in kinds or e["to"] in seen:
                    continue
                if e["kind"] == "handled_by" and not (cur.startswith("ep:") or (through_events and cur.startswith("ws:"))):
                    continue
                seen[e["to"]] = (d + 1, cur)
                dq.append(e["to"])
        return seen

    def up(self, start: str, depth: int = 10, kinds=UP_KINDS, via_component: bool = True) -> dict[str, tuple[int, str | None]]:
        seen = {start: (0, None)}
        dq = deque([start])
        while dq:
            cur = dq.popleft()
            d = seen[cur][0]
            if d >= depth:
                continue
            for e in self.inc.get(cur, []):
                if e["kind"] not in kinds or e["from"] in seen:
                    continue
                if e["kind"] == "navigates":
                    continue
                seen[e["from"]] = (d + 1, cur)
                dq.append(e["from"])
            # a function's component (it lives inside it) counts as upstream too
            comp = self.component_of(cur) if via_component else None
            if comp and comp not in seen:
                seen[comp] = (d + 1, cur)
                dq.append(comp)
        return seen

    def impact(self, nid: str, up_depth: int = 10, down_depth: int = 6) -> dict:
        # a store is reached through the code that touches it
        ups = self.up(nid, up_depth, kinds=UP_KINDS | {"touches"} if nid.startswith("store:") else UP_KINDS)
        downs = self.down(nid, down_depth, kinds=DOWN_KINDS - {"triggers"} | {"emits"}, through_events=False)
        # events reach their listeners (a group of their own, not "what it calls")
        listeners = set()
        for ev in [x for x in downs if x.startswith("ws:")]:
            for e in self.out.get(ev, []):
                if e["kind"] == "handled_by" and e["to"] not in downs:
                    listeners.add(e["to"])
        pages = set()
        for x in ups:
            n = self.nodes.get(x, {})
            if n.get("kind") == "page":
                pages.add(x)
            for p in n.get("pages", []):
                pages.add(p)

        def group(ids):
            g = defaultdict(list)
            for x in ids:
                if x == nid or x not in self.nodes:
                    continue
                n = self.nodes[x]
                k = n["kind"]
                if k == "function":
                    k = "component" if n.get("component") else (f"{n.get('side') or 'shared'} function")
                g[k].append(x)
            return {k: sorted(v) for k, v in g.items()}
        up_g = group(ups)
        up_g["page"] = sorted(set(up_g.get("page", [])) | pages)
        if not up_g["page"]:
            up_g.pop("page")
        down_g = group(downs)
        if listeners:
            down_g["listener"] = sorted(listeners)
        return {"target": nid, "upstream": up_g, "downstream": down_g}

    def path(self, a: str, b: str, depth: int = 14) -> list[str] | None:
        """Shortest signal path a -> b (forward first, then backward, then either way)."""
        for kinds_fwd in (True, False):
            src, dst = (a, b) if kinds_fwd else (b, a)
            seen = {src: None}
            dq = deque([(src, 0)])
            while dq:
                cur, d = dq.popleft()
                if cur == dst:
                    out = [cur]
                    while seen[out[-1]] is not None:
                        out.append(seen[out[-1]])
                    out.reverse()
                    return out if kinds_fwd else list(reversed(out))
                if d >= depth:
                    continue
                nxt = [e["to"] for e in self.out.get(cur, []) if e["kind"] in DOWN_KINDS | {"renders", "contains", "handled_by", "navigates"}]
                comp = cur if self.nodes.get(cur, {}).get("kind") == "page" else None
                if comp:
                    nxt += [e["to"] for e in self.out.get(cur, []) if e["kind"] == "renders"]
                for x in nxt:
                    if x not in seen:
                        seen[x] = cur
                        dq.append((x, d + 1))
        # undirected, as a last resort (says so)
        seen = {a: None}
        dq = deque([a])
        while dq:
            cur = dq.popleft()
            if cur == b:
                out = [cur]
                while seen[out[-1]] is not None:
                    out.append(seen[out[-1]])
                return list(reversed(out))
            for e in self.out.get(cur, []) + self.inc.get(cur, []):
                x = e["to"] if e["from"] == cur else e["from"]
                if x not in seen:
                    seen[x] = cur
                    dq.append(x)
        return None

    def edge_between(self, a: str, b: str) -> dict | None:
        for e in self.out.get(a, []):
            if e["to"] == b:
                return e
        for e in self.out.get(b, []):
            if e["to"] == a:
                return dict(e, reverse=True)
        return None

    # ---- trace
    def trace(self, q: str, limit: int = 3) -> list[dict]:
        """Signal chains through the node q names: page -> element -> ... -> endpoint ->
        handler -> store/broadcast -> who hears it."""
        hits = self.find(q)
        if not hits:
            return []
        start = hits[0]
        n = self.nodes[start]
        chains = []
        if n["kind"] == "page" or (n["kind"] == "function" and n.get("component") and not self._signals(start)):
            comp = start
            if n["kind"] == "page":
                comp = next((e["to"] for e in self.out.get(start, []) if e["kind"] == "renders"), None)
            els = self._elements_under(comp) if comp else []
            starts = [el for el in els if self._signals(el)][:limit]
        else:
            starts = [start]
        for s in starts:
            chains.extend(self._chains_from(s, limit))
            if len(chains) >= limit:
                break
        return chains[:limit]

    def _elements_under(self, comp: str, depth: int = 5) -> list[str]:
        out = []
        seen = set()
        dq = deque([(comp, 0)])
        while dq:
            c, d = dq.popleft()
            if c in seen or d > depth:
                continue
            seen.add(c)
            for e in self.out.get(c, []):
                if e["kind"] == "contains":
                    out.append(e["to"])
                elif e["kind"] == "renders":
                    dq.append((e["to"], d + 1))
        return out

    def _signals(self, nid: str, depth: int = 9) -> list[str]:
        r = self.down(nid, depth, kinds={"calls", "prop", "triggers"} | {"hits"})
        return [x for x in r if x.startswith("ep:")]

    def _chains_from(self, start: str, limit: int) -> list[dict]:
        r = self.down(start, 10, kinds={"calls", "prop", "triggers", "hits"})
        # nearest first; on a tie the write before the GETs (a reload after an action is the usual GET)
        eps = sorted([x for x in r if x.startswith("ep:")], key=lambda x: (r[x][0], x.startswith("ep:GET ")))
        if not eps:
            if start.startswith("ep:"):
                eps = [start]
            else:
                # a server function: go up to an endpoint instead
                u = self.up(start, 8)
                eps = sorted([x for x in u if x.startswith("ep:")], key=lambda x: u[x][0])[:1]
                if not eps:
                    return [{"start": start, "steps": self._up_steps(start), "endpoint": None,
                             "server": self._server_tree(start), "note": "no endpoint reached"}]
                return [{"start": start, "steps": self._up_steps(eps[0]) + [eps[0]], "endpoint": eps[0],
                         "server": self._server_tree(self._handler(eps[0]) or start, focus=start),
                         "hearers": self._hearers(self._handler(eps[0]) or start)}]
        out = []
        for ep in eps[:limit]:
            down_steps = []
            cur = ep
            while cur is not None and cur != start:
                down_steps.append(cur)
                cur = r[cur][1]
            down_steps.reverse()
            up = self._up_steps(start)
            handler = self._handler(ep)
            out.append({"start": start, "steps": up + [start] + down_steps, "endpoint": ep,
                        "server": self._server_tree(handler) if handler else None,
                        "hearers": self._hearers(handler) if handler else []})
        return out

    def _handler(self, ep: str) -> str | None:
        return next((e["to"] for e in self.out.get(ep, []) if e["kind"] == "handled_by"), None)

    def _up_steps(self, nid: str) -> list[str]:
        """From a page down to nid: page, components, element (the way in)."""
        u = self.up(nid, 12, kinds={"triggers", "contains", "renders", "calls", "prop", "hits"}, via_component=False)
        pages = [x for x in u if self.nodes.get(x, {}).get("kind") == "page"]
        if not pages:
            u = self.up(nid, 12, kinds={"triggers", "contains", "renders", "calls", "prop", "hits"})
            pages = [x for x in u if self.nodes.get(x, {}).get("kind") == "page"]
        if not pages:
            # through the component's page list
            comp = self.component_of(nid) or (self.nodes.get(nid, {}).get("owner") if self.nodes.get(nid, {}).get("kind") == "element" else None)
            ps = self.nodes.get(comp, {}).get("pages", []) if comp else []
            if ps:
                p = sorted(ps)[0]
                chain = self.path(p, comp) or [p, comp]
                return chain + ([] if nid == comp else self._between(comp, nid))
            return []
        best = min(pages, key=lambda p: (u[p][0], self.nodes[p].get("registry") != "root"))
        out = []
        cur = best
        while cur is not None and cur != nid:
            out.append(cur)
            cur = u[cur][1]
        return out

    def _between(self, comp: str, nid: str) -> list[str]:
        p = self.path(comp, nid)
        return p[1:-1] if p else []

    def _server_tree(self, fn: str, depth: int = 4, focus: str | None = None) -> list[dict]:
        """The handler's calls, pruned to branches that reach a store, a broadcast or focus."""
        def build(nid, d, seen):
            kids = []
            for e in self.out.get(nid, []):
                t = e["to"]
                if t in seen:
                    continue
                if e["kind"] in ("touches", "emits"):
                    kids.append({"id": t, "line": e.get("line"), "kind": e["kind"], "kids": [], "op": e.get("op")})
                elif e["kind"] in ("calls", "prop") and d < depth:
                    sub = build(t, d + 1, seen | {t})
                    if sub or t == focus:
                        kids.append({"id": t, "line": e.get("line"), "kind": "calls", "kids": sub})
            return kids
        return build(fn, 0, {fn})

    def _hearers(self, fn: str) -> list[dict]:
        out = []
        r = self.down(fn, 6, kinds={"calls", "prop", "emits"})
        for ev in sorted(x for x in r if x.startswith("ws:")):
            subs = [e["to"] for e in self.out.get(ev, []) if e["kind"] == "handled_by"]
            out.append({"event": ev, "subscribers": [
                {"id": s, "components": ([self.component_of(s)] if self.component_of(s) else self._caller_components(s))}
                for s in subs]})
        return out

    def _caller_components(self, fn: str) -> list[str]:
        """The components that use fn (directly, or through the hook it lives in)."""
        n = self.nodes.get(fn)
        starts = [fn]
        if n and n["kind"] == "function" and "." in n["name"]:
            starts.append(f"fn:{n['file']}#{n['name'].split('.')[0]}")
        out = []
        for s0 in starts:
            u = self.up(s0, 4, kinds={"calls"})
            for c in sorted((x for x in u if self.nodes.get(x, {}).get("component")), key=lambda c: u[c][0]):
                if c not in out:
                    out.append(c)
        return out


def _path_like(q: str, pattern: str) -> bool:
    a = [s for s in q.split("/") if s]
    b = [s for s in pattern.split("/") if s]
    if len(a) != len(b):
        return False
    return all(x == y or x.startswith(":") or y.startswith(":") for x, y in zip(a, b))


# ---- text output -------------------------------------------------------------------

KIND_MARK = {"page": "page", "element": "el", "function": "fn", "endpoint": "⇒", "store": "▪", "event": "⇄"}


def _sinks(kids: list[dict]) -> list[str]:
    out: list[str] = []
    for k in kids:
        if not k["kids"] and k["kind"] in ("touches", "emits"):
            out.append(k["id"])
        out.extend(_sinks(k["kids"]))
    return out


def _sink_text(g: Graph, ids: list[str], cap: int = 4) -> str:
    seen = []
    for i in ids:
        lab = g.label(i)
        if lab not in seen:
            seen.append(lab)
    db = [("?" if "(table unknown)" in s else s[3:].split(" ", 1)[-1]) for s in seen if s.startswith("db ")]
    other = [s for s in seen if not s.startswith("db ")]
    parts = []
    if db:
        tables = []
        for t in db:
            if t not in tables:
                tables.append(t)
        parts.append("db " + ", ".join(tables[:cap]) + (f" (+{len(tables) - cap})" if len(tables) > cap else ""))
    parts += other[:cap]
    return " · ".join(parts)


def render_tree(g: Graph, kids: list[dict], d: int, full: bool = False, depth: int = 0) -> list[str]:
    """A handler's call tree: every call with what it ends up touching. Compact unless full:
    two levels of calls, the stores and broadcasts below each folded onto its line."""
    lines = []
    direct = [k for k in kids if k["kind"] in ("touches", "emits")]
    calls = [k for k in kids if k["kind"] == "calls"]
    grouped: dict[str, list] = {}
    for k in direct:
        n = g.nodes.get(k["id"], {"kind": "?"})
        mk = "⇄" if n["kind"] == "event" else "▪"
        lab = g.label(k["id"])
        if k.get("op") and lab.startswith("db "):
            lab = f"db {k['op']} {lab[3:]}"
        grouped.setdefault(f"{mk} {lab}", []).extend([k["line"]] if k.get("line") else [])
    for lab, ls in grouped.items():
        ls = sorted(set(ls))
        at = (f"    line {ls[0]}" if len(ls) == 1 else f"    lines {', '.join(map(str, ls))}") if ls else ""
        lines.append(f"{'  ' * d}{lab}{at}")
    for k in calls:
        if full or depth < 1:
            lines.append(f"{'  ' * d}→ {g.label(k['id'])}    {g.where(k['id'])}")
            lines.extend(render_tree(g, k["kids"], d + 1, full, depth + 1))
        else:
            sinks = _sinks(k["kids"])
            lines.append(f"{'  ' * d}→ {g.label(k['id'])}    {g.where(k['id'])}" + (f"    ⟶ {_sink_text(g, sinks)}" if sinks else ""))
    return lines


def render_trace(g: Graph, chains: list[dict], q: str, full: bool = False) -> str:
    if not chains:
        return f"trace {q}: nothing in the atlas matches; try a component, element text, function or /path\n"
    lines = []
    for i, ch in enumerate(chains, 1):
        lines.append(f"trace {q}" + (f"  ({i}/{len(chains)})" if len(chains) > 1 else ""))
        ind = 0
        prev = None
        for s in ch["steps"]:
            n = g.nodes.get(s, {"kind": "?", "name": s})
            kind = n["kind"]
            if kind == "function" and n.get("component"):
                kind = "component"
            e = g.edge_between(prev, s) if prev else None
            how = ""
            if e:
                if e["kind"] == "prop":
                    how = f"via prop {e.get('prop')} "
                elif e["kind"] == "triggers":
                    how = f"{e.get('attr')} "
                elif e["kind"] == "hits":
                    how = ""
            mark = {"page": "▣", "component": "◆", "element": "▢", "function": "→", "endpoint": "⇒"}.get(kind, "·")
            text = g.label(s)
            if kind == "endpoint":
                via = (e or {}).get("via") or []
                if via:
                    text += "   (through " + " → ".join(g.label(v) for v in via) + ")"
                mw = n.get("middleware")
                if mw:
                    text += f"   [{', '.join(mw)}]"
            lines.append(f"{'  ' * ind}{mark} {how}{text}    {g.where(s)}")
            if kind in ("page", "component"):
                ind += 1
            prev = s
        server = ch.get("server")
        ep = ch.get("endpoint")
        if ep:
            h = g._handler(ep)
            if h:
                lines.append(f"{'  ' * (ind + 1)}handler {g.label(h)}    {g.where(h)}")
                lines.extend(render_tree(g, server or [], ind + 2, full=full))
        for hr in ch.get("hearers") or []:
            subs = hr["subscribers"]
            if not subs:
                lines.append(f"{'  ' * (ind + 2)}⇄ {hr['event']}: no client view subscribes")
                continue
            for s in subs:
                comps = s.get("components") or []
                where = ", ".join(g.label(c) for c in comps[:3]) or "?"
                pages = sorted({g.nodes[p]["name"] for c in comps for p in g.nodes.get(c, {}).get("pages", []) if p in g.nodes})
                lines.append(f"{'  ' * (ind + 2)}⇄ {hr['event']} heard by {g.label(s['id'])} in {where}"
                             + (f" (on {', '.join(pages[:4])}{'…' if len(pages) > 4 else ''})" if pages else "")
                             + f"    {g.where(s['id'])}")
        if ch.get("note"):
            lines.append(f"  ({ch['note']})")
        lines.append("")
    return "\n".join(lines)
