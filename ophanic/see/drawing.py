"""A drawing, read for comparison with a build: every ◆component's box as fractions of
the drawing, its enclosing ◆component, and the rows it shares widths in.

Uses the existing parser (segment_document + parse_diagram) unchanged. One thing the
parser doesn't need but `see` does: the full name of a component whose label wrapped
inside a narrow box (`◆Qu` / `eue` / `Fil` ...). The box's label lines are joined back
together here, so `◆QueueFilters` can still be matched to `data-c="QueueFilters"`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..lexer import segment_document
from ..models import Direction, LayoutNode, NodeType
from ..parser import parse_diagram, parse_tokens
from .grid import Box

BOX_CHARS = set("┌┐└┘│─├┤┬┴┼═║╔╗╚╝╠╣╦╩╬╭╮╯╰")


@dataclass
class DrawnComp:
    name: str               # as the parser read it (may be cut short by wrapping)
    key: str                # the label's lines joined, spaces dropped, ◆ dropped
    box: Box                # fractions of the drawing: 0..1 across, 0..1 down
    ancestors: list["DrawnComp"] = field(default_factory=list)  # nearest first
    wrapped: bool = False

    @property
    def parent(self) -> "DrawnComp | None":
        return self.ancestors[0] if self.ancestors else None


@dataclass
class DrawnRow:
    """A row container's direct children that are components, in drawn order."""
    comps: list[DrawnComp]


@dataclass
class DrawnLayout:
    name: str               # the breakpoint block's tag: desktop, narrow, empty, 390 ...
    comps: list[DrawnComp]
    rows: list[DrawnRow]


def label_lines(lines: list[str], node: LayoutNode) -> list[str]:
    """The text lines at the top of a box, up to its first nested box or blank line."""
    bb = node.source_bounds
    if bb is None:
        return []
    out = []
    for row in range(bb.top + 1, bb.bottom):
        seg = lines[row][bb.left + 1:bb.right] if row < len(lines) else ""
        s = seg.strip()
        if not s or s[0] in BOX_CHARS:
            break
        for k, ch in enumerate(s):
            if ch in BOX_CHARS:
                s = s[:k].strip()
                break
        out.append(s)
    return out


def _is_comp(node: LayoutNode) -> bool:
    return bool(node.name) and (node.type == NodeType.COMPONENT_REF or node.component)


def layout_from_tree(name: str, root: LayoutNode, lines: list[str]) -> DrawnLayout:
    rb = root.source_bounds
    W = max(rb.width, 1) if rb else 1
    H = max(rb.height, 1) if rb else 1
    comps: list[DrawnComp] = []
    rows: list[DrawnRow] = []

    def frac(node: LayoutNode) -> Box:
        b = node.source_bounds
        if b is None or rb is None:
            return Box(0, 0, 1, 1)
        return Box((b.left - rb.left) / W, (b.top - rb.top) / H,
                   (b.right + 1 - rb.left) / W, (b.bottom + 1 - rb.top) / H)

    def walk(node: LayoutNode, anc: list[DrawnComp]) -> DrawnComp | None:
        me = None
        if _is_comp(node):
            lab = label_lines(lines, node)
            joined = "".join(lab).replace(" ", "")
            if "◆" in joined:
                joined = joined[joined.index("◆") + 1:]
            inner = node.source_bounds.width - 4 if node.source_bounds else 0
            wrapped = len(lab) > 1 and len(lab[0]) >= inner  # the label filled its line
            me = DrawnComp(name=node.name, key=joined or node.name, box=frac(node), ancestors=list(anc),
                           wrapped=wrapped)
            comps.append(me)
        kids = [walk(ch, ([me] + anc) if me else anc) for ch in node.children]
        if node.direction == Direction.ROW:
            direct = [k for k in kids if k is not None]
            if len(direct) >= 2:
                rows.append(DrawnRow(direct))
        return me

    walk(root, [])
    return DrawnLayout(name=name, comps=comps, rows=rows)


def load_drawing(path: str | Path) -> list[DrawnLayout]:
    text = Path(path).read_text(encoding="utf-8")
    seg = segment_document(text)
    tokens = parse_tokens(seg.tokens) if seg.tokens else None
    out = []
    for bp in seg.breakpoints:
        for diagram in bp.diagrams:
            root = parse_diagram(diagram, tokens)
            if root is not None:
                out.append(layout_from_tree(bp.name, root, diagram.get_content()))
    return out


def match_name(dc: DrawnComp, built: list[str]) -> str | None:
    """The built component a drawn one means: exact name, then case-insensitive, then the
    longest built name the drawn label starts with (a label that wrapped in a narrow box),
    then a unique built name the cut-short drawn name starts."""
    if dc.name in built:
        return dc.name
    low = {b.lower(): b for b in built}
    if dc.name.lower() in low:
        return low[dc.name.lower()]
    for b in sorted(built, key=len, reverse=True):
        if dc.key.lower().startswith(b.lower()) and len(b) >= len(dc.name):
            return b
    if len(dc.name) >= 3:
        cands = [b for b in built if b.lower().startswith(dc.name.lower())]
        if len(cands) == 1:
            return cands[0]
    return None
