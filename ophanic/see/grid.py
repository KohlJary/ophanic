"""The tile map: rendered boxes projected onto a character grid, Dwarf Fortress style.

Everything here is pure Python over plain data, so it runs (and is tested) without a
browser. A capture is what the browser hands back for one page at one width in one
state: the viewport, the page size, and every component's boxes.

Each cell of the grid shows the glyph of the smallest component covering the cell's
centre; '.' is floor (no component). Glyphs go A-Z, a-z, 0-9 in document order.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

GLYPHS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
FLOOR = "."
STRAY = "?"  # visible text that no component covers
EPS = 4  # px of slack for borders, gaps and rounding


@dataclass
class Box:
    l: float
    t: float
    r: float
    b: float

    @property
    def w(self) -> float:
        return self.r - self.l

    @property
    def h(self) -> float:
        return self.b - self.t

    @property
    def area(self) -> float:
        return max(self.w, 0) * max(self.h, 0)

    def contains(self, other: "Box", slack: float = 2) -> bool:
        return (other.l >= self.l - slack and other.r <= self.r + slack
                and other.t >= self.t - slack and other.b <= self.b + slack)

    def covers(self, x: float, y: float) -> bool:
        return self.l <= x < self.r and self.t <= y < self.b

    def overlap(self, other: "Box") -> tuple[float, float]:
        return (min(self.r, other.r) - max(self.l, other.l),
                min(self.b, other.b) - max(self.t, other.t))


def relation(a: Box, b: Box, eps: float = EPS) -> str | None:
    """Where a sits relative to b: 'left of', 'right of', 'above', 'below', or None
    (overlapping, or diagonal with no shared row or column)."""
    ox, oy = a.overlap(b)
    if oy > 0 and a.r <= b.l + eps:
        return "left of"
    if oy > 0 and b.r <= a.l + eps:
        return "right of"
    if a.b <= b.t + eps:
        return "above"
    if b.b <= a.t + eps:
        return "below"
    return None


@dataclass
class Component:
    """Every element with one name: one glyph, one or more boxes."""
    name: str
    boxes: list[Box] = field(default_factory=list)  # visible instances only
    count: int = 0  # instances, visible or not
    visible: bool = False
    parent: str | None = None  # nearest enclosing component, in the DOM
    ancestors: list[str] = field(default_factory=list)  # nearest first
    depth: int = 0
    pos: str = ""  # 'fixed' or 'sticky' when the box is pinned
    contents: bool = False  # display: contents: no box of its own, children laid out in its parent
    text: str = ""  # leaf components only: the start of their visible text
    glyph: str = ""
    order: int = 0

    @property
    def box(self) -> Box | None:
        return self.boxes[0] if self.boxes else None


@dataclass
class Capture:
    state: str
    width: int
    vw: int
    vh: int
    sw: int
    sh: int
    mode: str
    components: dict[str, Component]
    overflow: list[dict] = field(default_factory=list)   # {comp, text, by}
    untagged: list[dict] = field(default_factory=list)   # {text, box}
    empty: list[dict] = field(default_factory=list)      # {comp, text, items}
    truncated: int = 0  # components past the glyph supply


def capture_from_raw(raw: dict[str, Any], state: str, width: int) -> Capture:
    """Group the browser's per-element list into named components."""
    els = raw.get("els", [])
    comps: dict[str, Component] = {}

    def anc_names(i: int) -> list[str]:
        out, p, seen = [], els[i].get("parent", -1), set()
        while p is not None and p >= 0 and p not in seen:
            seen.add(p)
            n = els[p]["name"]
            if n not in out and n != els[i]["name"]:
                out.append(n)
            p = els[p].get("parent", -1)
        return out

    first: dict[str, int] = {}  # first visible instance, else the first instance
    for i, e in enumerate(els):
        c = comps.get(e["name"])
        if c is None:
            c = comps[e["name"]] = Component(name=e["name"], order=len(comps))
            first[e["name"]] = i
        c.count += 1
        if e.get("vis"):
            c.boxes.append(Box(e["l"], e["t"], e["r"], e["b"]))
            if not c.visible:
                first[e["name"]] = i
            c.visible = True
            c.pos = c.pos or e.get("pos", "")
        elif e.get("contents"):
            c.contents = True
    for name, c in comps.items():
        i = first[name]
        c.ancestors = anc_names(i)
        c.parent = c.ancestors[0] if c.ancestors else None
        c.depth = len(c.ancestors)
        if els[i].get("leaf"):
            c.text = els[i].get("text", "")
    for i, (name, c) in enumerate(comps.items()):
        c.glyph = GLYPHS[i] if i < len(GLYPHS) else ""
    def name_of(i):
        return els[i]["name"] if i is not None and 0 <= i < len(els) else None
    return Capture(
        state=state, width=width, vw=raw["vw"], vh=raw["vh"], sw=raw["sw"], sh=raw["sh"],
        mode=raw.get("mode", "data-c"), components=comps,
        overflow=[dict(comp=name_of(o.get("el")), text=o["text"], by=o["by"]) for o in raw.get("overflow", [])],
        untagged=[dict(text=u["text"], box=Box(u["l"], u["t"], u["r"], u["b"])) for u in raw.get("untagged", [])],
        empty=[dict(comp=name_of(o.get("el")), text=o["text"], items=o["items"]) for o in raw.get("empty", [])],
        truncated=max(0, len(comps) - len(GLYPHS)),
    )


# ---- the map ---------------------------------------------------------------------

@dataclass
class TileMap:
    rows: list[str]
    px_col: float
    px_row: float
    cols: int          # columns that cover the viewport
    total_cols: int    # wider than cols when the page scrolls sideways


def project(cap: Capture, cols: int = 64, max_rows: int = 40) -> TileMap:
    """Project every visible box onto a grid `cols` wide (the viewport's width).

    Cells are about twice as tall as wide, so a row is two columns' worth of pixels,
    until the page would need more than `max_rows` rows; then rows get taller.
    Content past the viewport's right edge gets extra columns rather than being cut.
    """
    px_col = cap.vw / cols
    page_w = max(cap.vw, cap.sw)
    total_cols = max(cols, math.ceil(page_w / px_col - 1e-6))
    page_h = max(cap.sh, 1)
    px_row = px_col * 2
    nrows = max(1, math.ceil(page_h / px_row - 1e-6))
    if nrows > max_rows:
        nrows = max_rows
        px_row = page_h / max_rows
    placed = [c for c in cap.components.values() if c.visible and c.glyph]
    grid = [[FLOOR] * total_cols for _ in range(nrows)]
    seen: set[str] = set()
    for r in range(nrows):
        y = (r + 0.5) * px_row
        for col in range(total_cols):
            x = (col + 0.5) * px_col
            best, best_area = None, None
            for c in placed:
                for bx in c.boxes:
                    if bx.covers(x, y):
                        a = bx.area
                        # smallest wins; on a tie, the later (deeper) one
                        if best_area is None or a < best_area or (a == best_area and c.order > best.order):
                            best, best_area = c, a
            if best is not None:
                grid[r][col] = best.glyph
                seen.add(best.name)
    # a box too thin to own a cell centre (a 32px header in 40px rows) still shows: a strip
    # along its middle row, over floor or its own ancestors, never over anything inside it.
    # A leaf that finds no room takes the cell at its centre regardless.
    glyph_of = {c.name: c.glyph for c in placed}
    parents = {c.parent for c in placed}
    for c in sorted((c for c in placed if c.name not in seen), key=lambda c: -c.box.area):
        allowed = {FLOOR} | {glyph_of[a] for a in c.ancestors if a in glyph_of}
        for bx in c.boxes[:8]:
            r = min(nrows - 1, max(0, int(((bx.t + bx.b) / 2) / px_row)))
            c0 = min(total_cols - 1, max(0, int(bx.l // px_col)))
            c1 = min(total_cols - 1, max(c0, math.ceil(bx.r / px_col) - 1))
            hit = False
            for col in range(c0, c1 + 1):
                if grid[r][col] in allowed:
                    grid[r][col] = c.glyph
                    hit = True
            if not hit and c.name not in parents:
                grid[r][min(total_cols - 1, max(0, int(((bx.l + bx.r) / 2) / px_col)))] = c.glyph
    # stray text (outside every component) shows as '?' on the floor it sits on
    for u in cap.untagged:
        bx = u["box"]
        hit = False
        for r in range(nrows):
            for col in range(total_cols):
                if bx.covers((col + 0.5) * px_col, (r + 0.5) * px_row) and grid[r][col] == FLOOR:
                    grid[r][col] = STRAY
                    hit = True
        if not hit:
            col = min(total_cols - 1, max(0, int(((bx.l + bx.r) / 2) / px_col)))
            r = min(nrows - 1, max(0, int(((bx.t + bx.b) / 2) / px_row)))
            if grid[r][col] == FLOOR:
                grid[r][col] = STRAY
    return TileMap(rows=["".join(g) for g in grid], px_col=px_col, px_row=px_row,
                   cols=cols, total_cols=total_cols)


def legend(cap: Capture, tm: TileMap) -> list[dict]:
    out = []
    for c in cap.components.values():
        item: dict[str, Any] = dict(glyph=c.glyph, name=c.name, depth=c.depth, count=c.count,
                                    visible=c.visible, parent=c.parent)
        if c.visible:
            b = c.box
            item.update(
                w_pct=round(100 * b.w / cap.vw), h_pct=round(100 * b.h / cap.vh),
                x_pct=round(100 * b.l / cap.vw), y_px=round(b.t), w_px=round(b.w), h_px=round(b.h),
                cols=(int(b.l // tm.px_col), max(int(b.l // tm.px_col), math.ceil(b.r / tm.px_col) - 1)),
                rows=(int(b.t // tm.px_row), max(int(b.t // tm.px_row), math.ceil(b.b / tm.px_row) - 1)),
                shown=sum(1 for _ in c.boxes),
            )
            if c.pos:
                item["pos"] = c.pos
        elif c.contents:
            item["contents"] = True
        if c.text:
            item["text"] = c.text
        out.append(item)
    return out


def notices(cap: Capture) -> list[str]:
    """Short plain-language flags: sideways scroll, text overflow, sibling overlaps,
    content outside every component, an empty state shown next to real items."""
    out: list[str] = []
    vis = [c for c in cap.components.values() if c.visible]
    if cap.sw > cap.vw + 1:
        worst = max(vis, key=lambda c: max(b.r for b in c.boxes), default=None)
        who = ""
        if worst and max(b.r for b in worst.boxes) > cap.vw + 1:
            who = f"; widest: {worst.name} reaches {round(max(b.r for b in worst.boxes))}px"
        out.append(f"the page scrolls sideways: {cap.sw}px of content in a {cap.vw}px viewport{who}")
    for c in vis:
        if all(b.l >= cap.vw for b in c.boxes):
            out.append(f"{c.name} is off-screen to the right (starts at {round(c.box.l)}px, viewport {cap.vw}px)")
    for o in cap.overflow:
        where = f" in {o['comp']}" if o.get("comp") else ""
        out.append(f"text overflows its box by {o['by']}px{where}: \"{o['text']}\"")
    # overlaps between siblings (same parent component), neither containing the other
    by_parent: dict[str | None, list[Component]] = {}
    for c in vis:
        by_parent.setdefault(c.parent, []).append(c)
    for sibs in by_parent.values():
        for i, a in enumerate(sibs):
            for b in sibs[i + 1:]:
                A, B = a.box, b.box
                ox, oy = A.overlap(B)
                if ox > EPS and oy > EPS and not A.contains(B) and not B.contains(A):
                    tag = f" ({a.name if a.pos else b.name} is {a.pos or b.pos})" if a.pos or b.pos else ""
                    out.append(f"{a.name} and {b.name} overlap by {round(ox)}×{round(oy)}px{tag}")
    if cap.untagged:
        out.append("text outside every component ('?' on the map): "
                   + ", ".join(f"\"{u['text']}\" (y{round(u['box'].t)})" for u in cap.untagged))
    for e in cap.empty:
        where = f" in {e['comp']}" if e.get("comp") else ""
        out.append(f"empty-state text \"{e['text']}\" is showing{where} next to {e['items']} real items")
    if cap.truncated:
        out.append(f"{cap.truncated} more components than glyphs; they're in the legend without a glyph")
    return out


# ---- text ------------------------------------------------------------------------

def render_text(cap: Capture, tm: TileMap, title: str = "") -> str:
    lines = []
    head = f"{title}  " if title else ""
    lines.append(f"{head}[{cap.state} @ {cap.width}px]  viewport {cap.vw}×{cap.vh}, page {cap.sw}×{cap.sh}"
                 f"  ({cap.mode})")
    note = f"1 col = {tm.px_col:.0f}px, 1 row = {tm.px_row:.0f}px; '{FLOOR}' = no component"
    if cap.untagged:
        note += f", '{STRAY}' = text outside every component"
    if tm.total_cols > tm.cols:
        note += f"; the viewport ends after col {tm.cols - 1}, cols past it are off-screen"
    lines.append(note)
    ruler = "".join(str((i // 10) % 10) if i % 10 == 0 else " " for i in range(tm.total_cols))
    lines.append("    " + ruler)
    for r, row in enumerate(tm.rows):
        if tm.total_cols > tm.cols:
            row = row[:tm.cols] + "|" + row[tm.cols:]
        lines.append(f"{r:>3} {row}")
    leg = legend(cap, tm)
    shown = [i for i in leg if i["visible"]]
    hidden = [i for i in leg if not i["visible"]]
    if shown:
        lines.append("legend (w and h in % of the viewport; x in %, y in px from the top)")
        width = max(len("  " * i["depth"] + i["name"]) for i in shown)
        width = min(width, 34)
        for i in shown:
            name = ("  " * i["depth"] + i["name"])[:34]
            cnt = f" ×{i['count']}" if i["count"] > 1 else ""
            fx = f" {i['pos']}" if i.get("pos") else ""
            txt = f"  \"{i['text']}\"" if i.get("text") else ""
            c0, c1 = i["cols"]
            r0, r1 = i["rows"]
            lines.append(f"  {i['glyph'] or '-'} {name:<{width}}{cnt}  w{i['w_pct']}% h{i['h_pct']}%"
                         f"  at x{i['x_pct']}% y{i['y_px']}  (cols {c0}-{c1}, rows {r0}-{r1}){fx}{txt}")
    if hidden:
        def hid(i):
            s = i["name"] + (f" ×{i['count']}" if i["count"] > 1 else "")
            return s + (" (display: contents: no box of its own, its children are laid out in its parent)"
                        if i.get("contents") else "")
        lines.append("hidden: " + ", ".join(hid(i) for i in hidden))
    ns = notices(cap)
    if ns:
        lines.append("notices")
        lines.extend(f"  - {n}" for n in ns)
    return "\n".join(lines)


def capture_json(cap: Capture, tm: TileMap) -> dict:
    return dict(state=cap.state, width=cap.width, viewport=[cap.vw, cap.vh], page=[cap.sw, cap.sh],
                mode=cap.mode, scale=dict(px_per_col=round(tm.px_col, 2), px_per_row=round(tm.px_row, 2),
                                          viewport_cols=tm.cols),
                map=tm.rows, legend=legend(cap, tm),
                hidden=[c.name for c in cap.components.values() if not c.visible],
                notices=notices(cap))
