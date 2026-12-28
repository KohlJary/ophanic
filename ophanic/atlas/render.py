"""The atlas as Ophanic drawings, linked by `◆Name ▸` (Name.oph sits next to it).

    sitemap.oph     every page, grouped by how it's registered, with where it navigates
    endpoints.oph   every endpoint, grouped by area
    Page_*.oph      one page's component tree; interactive elements carry their signal
    <Component>.oph a component used on more than one page, drawn once
    EP_*.oph        one endpoint: handler, middleware, who hits it
    H_*.oph         one handler's call tree, down to stores and broadcasts

Drawings are written as outlines and rendered by `ophanic draw`, so every
wall is exact and every file parses.
"""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from ..draw import DrawError, draw
from .graph import Graph, _sinks

WIDTH = 132
MAX_BOXES = 160
MANIFEST = ".atlas-files"


def slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_") or "x"


def page_ref(g: Graph, pid: str) -> str:
    n = g.nodes[pid]
    return "Page_" + slug(f"{n.get('registry', 'page')}_{n.get('page_id') or n['name']}")


def ep_ref(epid: str) -> str:
    return "EP_" + slug(epid[3:])


def handler_ref(epid: str) -> str:
    return "H_" + slug(epid[3:])


def q(text: str) -> str:
    """A plain-text box label for the outline."""
    t = text.replace('"', "'").replace("|", "/").strip() or "·"
    return f'"{t}"'


def tx(text: str) -> str:
    return text.replace("\n", " ")


class Outline:
    def __init__(self, title: str, width: int = WIDTH):
        self.lines = [f"# {title}", f"@desktop {width}"]
        self.boxes = 0

    def box(self, depth: int, label: str, text: list[str] = (), row: bool = False, zoom: bool = False,
            weight: int | None = None):
        self.boxes += 1
        if weight is None and not row:
            # a share of the row as wide as its longest line, so a ◆Name ▸ never wraps
            weight = max([len(label) + (2 if zoom else 0)] + [min(len(t), 40) for t in text]) + 4
        head = label + (" row" if row and label != "row" else "") + (f" {weight}" if weight else "") + (" ▸" if zoom else "")
        self.lines.append("  " * depth + head)
        for t in text:
            self.lines.append("  " * (depth + 1) + "| " + tx(t))

    @staticmethod
    def _weight(label: str, text, zoom: bool) -> int:
        return max([len(label) + (2 if zoom else 0)] + [min(len(t), 40) for t in text]) + 4

    def rows(self, depth: int, items: list[tuple]):
        """Items (label, text, zoom) packed into rows that fit the width, so no box is
        squeezed until its ◆Name ▸ wraps (row weights are shares, not minimums)."""
        avail = WIDTH - 4 * (depth + 1) - 2
        row, used = [], 0
        def flush():
            if len(row) == 1:
                label, text, zoom, w = row[0]
                self.box(depth, label, text, zoom=zoom, weight=w)
            elif row:
                self.box(depth, "row", row=True)
                for label, text, zoom, w in row:
                    self.box(depth + 1, label, text, zoom=zoom, weight=w)
        for label, text, zoom in items:
            w = self._weight(label, text, zoom)
            need = w + 5
            if row and used + need > avail:
                flush()
                row, used = [], 0
            row.append((label, list(text), zoom, w))
            used += need
        flush()

    def grid(self, depth: int, title: str | None, items: list[tuple]):
        """A titled group of boxes: one row when they fit, else rows that do."""
        avail = WIDTH - 4 * (depth + 1) - 2
        total = sum(self._weight(l, t, z) + 5 for l, t, z in items)
        if title is not None and total <= avail:
            self.box(depth, title, row=True)
            for label, text, zoom in items:
                self.box(depth + 1, label, list(text), zoom=zoom, weight=self._weight(label, text, zoom))
            return
        if title is not None:
            self.box(depth, title)
            depth += 1
        self.rows(depth, items)

    def render(self) -> str:
        return draw("\n".join(self.lines) + "\n")


def short(path: str | None) -> str:
    if not path:
        return ""
    parts = path.split("/")
    return "/".join(parts[-2:]) if len(parts) > 2 else path


def comp_name(g: Graph, cid: str) -> str:
    return g.nodes[cid]["name"].split(".")[-1]


def element_signals(g: Graph, eid: str) -> dict:
    """What an element sets off: endpoints, websocket emits, pages it opens."""
    r = g.down(eid, 9, kinds={"triggers", "calls", "prop", "hits", "emits", "navigates"})
    eps = sorted(x for x in r if x.startswith("ep:"))
    evs = sorted(x for x in r if x.startswith("ws:"))
    pages = sorted(x for x in r if x.startswith("page:"))
    return {"endpoints": eps, "events": evs, "pages": pages}


class Renderer:
    def __init__(self, g: Graph, title: str = "atlas", depth: int = 3):
        self.g = g
        self.title = title
        self.depth = depth
        self.files: dict[str, str] = {}
        self.shared: dict[str, str] = {}   # component id -> drawing name
        self._sig_cache: dict[str, dict] = {}

    def sig(self, eid: str) -> dict:
        if eid not in self._sig_cache:
            self._sig_cache[eid] = element_signals(self.g, eid)
        return self._sig_cache[eid]

    def comp_signals(self, cid: str, seen=None, depth: int = 0) -> int:
        """How many signal-carrying elements sit under a component (for pruning)."""
        seen = seen or set()
        if cid in seen or depth > 6:
            return 0
        seen.add(cid)
        n = 0
        for e in self.g.out.get(cid, []):
            if e["kind"] == "contains":
                s = self.sig(e["to"])
                n += bool(s["endpoints"] or s["events"] or s["pages"])
            elif e["kind"] == "renders":
                n += self.comp_signals(e["to"], seen, depth + 1)
        return n

    def all(self) -> dict[str, str]:
        g = self.g
        pages = sorted((n for n in g.nodes.values() if n["kind"] == "page"), key=lambda n: n["id"])
        # components on 2+ pages that carry signals get their own drawing
        used: set[str] = set()
        for n in g.nodes.values():
            if n.get("component") and len(n.get("pages", [])) >= 2 and self.comp_signals(n["id"]) and \
                    not any(e["kind"] == "renders" and e["to"] == n["id"] for p in pages for e in g.out.get(p["id"], [])):
                name = comp_name(g, n["id"])
                if name in used or name.lower().startswith(("page_", "ep_", "h_")):
                    name = f"{name}_{slug(Path(n['file']).stem)}"
                used.add(name)
                self.shared[n["id"]] = name
        self.files["sitemap"] = self.sitemap(pages)
        self.files["endpoints"] = self.endpoints()
        for p in pages:
            self.files[page_ref(g, p["id"])] = self.page(p["id"])
        for cid, name in self.shared.items():
            self.files[name] = self.component_file(cid, name)
        for n in g.nodes.values():
            if n["kind"] == "endpoint":
                self.files[ep_ref(n["id"])] = self.endpoint(n["id"])
                h = g._handler(n["id"])
                if h:
                    self.files[handler_ref(n["id"])] = self.handler(n["id"], h)
        return self.files

    # ---- sitemap
    def sitemap(self, pages: list[dict]) -> str:
        g = self.g
        eps = [n for n in g.nodes.values() if n["kind"] == "endpoint"]
        fns = [n for n in g.nodes.values() if n["kind"] == "function"]
        o = Outline(f"Sitemap · {self.title} (ophanic atlas)")
        o.box(0, "Sitemap", [f"{len(pages)} pages · {len(eps)} endpoints · {len(fns)} functions · "
                             f"zoom into any page box, or open endpoints.oph"])
        groups = defaultdict(list)
        for p in pages:
            groups[p.get("registry", "page")].append(p)
        order = sorted(groups, key=lambda k: (k != "root", k != "route", k != "View", k))
        for k in order:
            title = {"root": "entry (what the app mounts)", "route": "routes", "View": "views (registerView)"}.get(
                k, f"{k} registry (register{k})")
            items = []
            for p in groups[k]:
                comp = next((e["to"] for e in g.out.get(p["id"], []) if e["kind"] == "renders"), None)
                lines = [p["name"] + (f" · plugin {p['plugin']}" if p.get("plugin") else "")]
                if comp:
                    lines.append(f"◆{comp_name(g, comp)}")
                nav = sorted({e["to"] for e in g.out.get(p["id"], []) if e["kind"] == "navigates"})
                if nav:
                    lines.append("→ " + ", ".join(g.nodes[t]["name"] for t in nav[:4]) + ("…" if len(nav) > 4 else ""))
                hits = self.page_hits(p["id"])
                if hits:
                    lines.append(f"{len(hits)} endpoints")
                items.append((page_ref(g, p["id"]), lines, True))
            o.grid(1, q(f"{title} · {len(groups[k])}"), items)
        return o.render()

    def page_hits(self, pid: str) -> set[str]:
        g = self.g
        comp = next((e["to"] for e in g.out.get(pid, []) if e["kind"] == "renders"), None)
        if not comp:
            return set()
        out = set()
        for el in g._elements_under(comp):
            out.update(self.sig(el)["endpoints"])
        return out

    # ---- endpoints index
    def endpoints(self) -> str:
        g = self.g
        eps = sorted((n for n in g.nodes.values() if n["kind"] == "endpoint"), key=lambda n: (n["path"], n["method"]))
        o = Outline(f"Endpoints · {self.title} (ophanic atlas)")
        o.box(0, "Endpoints", [f"{len(eps)} endpoints, by area · zoom into any endpoint box for its handler and who hits it"])
        groups = defaultdict(list)
        for n in eps:
            segs = [s for s in n["path"].split("/") if s]
            key = "/" + "/".join(segs[:2] if segs[:1] == ["plugins"] else segs[:1])
            groups[key].append(n)
        for k in sorted(groups):
            items = []
            for n in groups[k]:
                hitters = [e for e in g.inc.get(n["id"], []) if e["kind"] == "hits"]
                items.append((ep_ref(n["id"]), [f"{n['method']} {n['path']}", f"hit by {len(hitters)}" if hitters else "no client hits"], True))
            o.grid(1, q(f"{k} · {len(groups[k])}"), items)
        return o.render()

    # ---- one page
    def page(self, pid: str) -> str:
        g = self.g
        n = g.nodes[pid]
        o = Outline(f"Page {n['name']} ({n.get('registry')}) · {n.get('file')}:{n.get('line')}")
        comp = next((e["to"] for e in g.out.get(pid, []) if e["kind"] == "renders"), None)
        meta = [f"{n.get('registry')} · id {n.get('page_id')}" + (f" · plugin {n['plugin']}" if n.get("plugin") else "")]
        nav = sorted({e["to"] for e in g.out.get(pid, []) if e["kind"] == "navigates"})
        if nav:
            meta.append("navigates to: " + ", ".join(page_ref(g, t) for t in nav[:6]))
        o.box(0, page_ref(g, pid), meta)
        if comp:
            self.comp_tree(o, comp, 1, set(), pid)
        else:
            o.box(1, q("component not resolved (see atlas.json unresolved.sitemap)"))
        return o.render()

    def component_file(self, cid: str, name: str) -> str:
        g = self.g
        n = g.nodes[cid]
        o = Outline(f"Component {name} · {n['file']}:{n['line']} · on {len(n.get('pages', []))} pages")
        o.box(0, name, [f"{short(n['file'])}:{n['line']}",
                        "on: " + ", ".join(g.nodes[p]["name"] for p in n.get("pages", [])[:8] if p in g.nodes)])
        self._children(o, cid, 1, {cid}, None, expand_shared=False)
        return o.render()

    def comp_tree(self, o: Outline, cid: str, depth: int, seen: set, pid: str | None):
        g = self.g
        n = g.nodes[cid]
        name = comp_name(g, cid)
        if cid in self.shared and depth > 1:
            o.box(depth, self.shared[cid], [f"on {len(n.get('pages', []))} pages · {short(n['file'])}:{n['line']}"], zoom=True)
            return
        o.box(depth, name if re.fullmatch(r"[A-Z][A-Za-z0-9_]*", name) else q(name), [f"{short(n['file'])}:{n['line']}"])
        self._children(o, cid, depth + 1, seen | {cid}, pid)

    def _children(self, o: Outline, cid: str, depth: int, seen: set, pid: str | None, expand_shared: bool = True):
        g = self.g
        kids = []
        for e in g.out.get(cid, []):
            if e["kind"] == "contains":
                s = self.sig(e["to"])
                if s["endpoints"] or s["events"] or s["pages"]:
                    kids.append((g.nodes[e["to"]].get("line", 0), "el", e["to"]))
            elif e["kind"] == "renders" and e["to"] not in seen:
                kids.append((e.get("line", 0), "comp", e["to"]))
        kids.sort()
        hidden = 0
        for _, kind, k in kids:
            if o.boxes >= MAX_BOXES:
                hidden += 1
                continue
            if kind == "el":
                self.element_box(o, k, depth)
            else:
                if depth > self.depth + 2 and not self.comp_signals(k):
                    hidden += 1
                    continue
                if not self.comp_signals(k) and depth > 2:
                    o.box(depth, comp_name(g, k) if re.fullmatch(r"[A-Z][A-Za-z0-9_]*", comp_name(g, k)) else q(comp_name(g, k)))
                    continue
                if depth > self.depth + 3:
                    o.box(depth, q(f"◆{comp_name(g, k)} (deeper: {self.comp_signals(k)} signals)"))
                    continue
                self.comp_tree(o, k, depth, seen, pid)
        if hidden:
            o.box(depth, q(f"+{hidden} more not drawn (budget); see atlas.json"))

    def element_box(self, o: Outline, eid: str, depth: int):
        g = self.g
        n = g.nodes[eid]
        s = self.sig(eid)
        attrs = sorted({e.get("attr", "on") for e in g.out.get(eid, []) if e["kind"] == "triggers"})
        lines = []
        for ep in s["endpoints"][:4]:
            lines.append(f"{'/'.join(attrs)} → {g.nodes[ep]['name']}")
        if len(s["endpoints"]) > 4:
            lines.append(f"+{len(s['endpoints']) - 4} more endpoints")
        for ev in s["events"][:3]:
            lines.append(f"⇄ {ev}")
        for p in s["pages"][:3]:
            lines.append(f"opens {g.nodes[p]['name']}")
        lines.append(f"line {n.get('line')}")
        o.box(depth, q(n["name"]), lines)
        if s["endpoints"]:
            o.rows(depth + 1, [(ep_ref(ep), [], True) for ep in s["endpoints"][:3]])

    # ---- one endpoint
    def endpoint(self, epid: str) -> str:
        g = self.g
        n = g.nodes[epid]
        h = g._handler(epid)
        o = Outline(f"Endpoint {n['name']} · {n.get('file')}:{n.get('line')}")
        meta = [n["name"], f"handler: {g.label(h)} · {g.where(h)}" if h else "handler: not resolved"]
        if n.get("middleware"):
            meta.append("middleware: " + ", ".join(n["middleware"]))
        if n.get("templated"):
            meta.append("path built from a template: one route per value")
        o.box(0, ep_ref(epid), meta)
        hitters = [e for e in g.inc.get(epid, []) if e["kind"] == "hits"]
        o.box(1, q(f"hit by · {len(hitters)} client functions"))
        pages = set()
        for e in sorted(hitters, key=lambda e: e["from"])[:24]:
            fn = e["from"]
            els = [x for x, (d, _) in g.up(fn, 6, kinds={"calls", "prop", "triggers"}, via_component=False).items()
                   if x.startswith("el:")]
            via = " → ".join(g.label(v) for v in e.get("via", []))
            line = f"{g.label(fn)} · {g.where(fn)}" + (f" (through {via})" if via else "")
            o.box(2, q(line), [f"from {g.nodes[x]['name']} in ◆{comp_name(g, g.nodes[x]['owner'])}"
                               for x in sorted(els)[:3] if g.nodes[x].get("owner") in g.nodes])
            for x in els:
                c = g.nodes[x].get("owner")
                for p in g.nodes.get(c, {}).get("pages", []):
                    pages.add(p)
        if len(hitters) > 24:
            o.box(2, q(f"+{len(hitters) - 24} more"))
        if pages:
            o.grid(1, q(f"on pages · {len(pages)}"), [(page_ref(g, p), [], True) for p in sorted(pages)[:12]])
        if h:
            r = g._server_tree(h)
            sinks = _sinks(r)
            o.box(1, handler_ref(epid), [f"calls {self.count_calls(r)} functions · touches {len({x for x in sinks if x.startswith('store:')})} stores"
                                         + (f" · emits {', '.join(sorted({x for x in sinks if x.startswith('ws:')}))}" if any(x.startswith('ws:') for x in sinks) else "")],
                  zoom=True)
        return o.render()

    def count_calls(self, kids) -> int:
        return sum(1 + self.count_calls(k["kids"]) for k in kids if k["kind"] == "calls")

    # ---- one handler's call tree
    def handler(self, epid: str, h: str) -> str:
        g = self.g
        o = Outline(f"Calls of {g.nodes[epid]['name']} · {g.where(h)} (depth {self.depth})")
        tree = g._server_tree(h, depth=self.depth)
        o.box(0, handler_ref(epid), [f"{g.label(h)} · {g.where(h)}"] + self._sink_lines(tree))
        self._calls(o, tree, 1, 1)
        return o.render()

    def _sink_lines(self, kids) -> list[str]:
        g = self.g
        out = []
        for k in kids:
            if k["kind"] in ("touches", "emits"):
                lab = g.label(k["id"])
                if k.get("op") and lab.startswith("db "):
                    lab = f"db {k['op']} {lab[3:]}"
                mk = "⇄" if k["id"].startswith("ws:") else "▪"
                out.append(f"{mk} {lab} (line {k.get('line')})")
        return out

    def _calls(self, o: Outline, kids, depth: int, level: int):
        g = self.g
        for k in kids:
            if k["kind"] != "calls" or o.boxes >= MAX_BOXES:
                continue
            o.box(depth, q(g.label(k["id"])), [g.where(k["id"])] + self._sink_lines(k["kids"]))
            if level < self.depth:
                self._calls(o, k["kids"], depth + 1, level + 1)


def write_drawings(g: Graph, out: Path, title: str, depth: int = 3) -> tuple[int, list[str]]:
    """Write every drawing into out; remove the ones a previous run wrote that are gone now."""
    out.mkdir(parents=True, exist_ok=True)
    r = Renderer(g, title, depth)
    errors = []
    files = {}
    try:
        files = r.all()
    except DrawError as e:  # one bad drawing shouldn't sink the atlas
        errors.append(str(e))
    old = set()
    man = out / MANIFEST
    if man.is_file():
        old = set(man.read_text(encoding="utf-8").split())
    written = set()
    for name, text in files.items():
        fn = f"{name}.oph"
        p = out / fn
        if not p.is_file() or p.read_text(encoding="utf-8") != text:
            p.write_text(text, encoding="utf-8")
        written.add(fn)
    for fn in old - written:
        try:
            (out / fn).unlink()
        except OSError:
            pass
    man.write_text("\n".join(sorted(written)) + "\n", encoding="utf-8")
    return len(written), errors
