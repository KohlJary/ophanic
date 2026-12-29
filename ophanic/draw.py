"""ophanic draw: write the tree, get the boxes.

Reading an Ophanic drawing is cheap for a model. Writing one by hand isn't:
keeping every wall aligned means counting characters, and models see tokens,
not columns. So the model writes an outline and this renders the drawing,
exact to the character, then checks it with Ophanic's own parser.

Outline format (indentation is containment, two spaces or a tab per level):

    # Plans view                      a title line (optional)
    @desktop 100                      a breakpoint, and its width in characters
    PlansView                         a component: drawn as ◆PlansView
      Header | Plans · Chapter House  text after | is a line inside the box
      Main row                        `row`: its children sit side by side
        Board 3                       a number is the share of a row's width
          NeedsYou
          | only money, data, name    an indented `| text` line is more text
        HouseChat 1
          Composer
    @narrow 44
    PlansView
      Board
      HouseChat

A name that starts lowercase or is in quotes is plain text, not a ◆component.
`row` on its own (no name) is an unnamed row. Children stack top to bottom
unless their parent says `row`. Boxes in a row are stretched to one height.

`Name >` (or `Name ▸`) means Name has a drawing of its own: it's drawn here
as one collapsed box, `◆Name ▸`, and its indented children are its own
drawing's content (`render_split` writes them to Name.oph). Big outlines
become an overview plus one file per busy region, linked by name.
"""
from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass, field

DEFAULT_WIDTH = 100
MIN_INNER = 4
WARNINGS: list[str] = []
# When True, a label too long for its box is a DrawError instead of being
# broken mid-word (zoom widens the drawing and tries again)
STRICT_LABELS = False


class DrawError(ValueError):
    pass


@dataclass
class Node:
    name: str | None
    component: bool = True
    row: bool = False
    weight: float = 1.0
    text: list[str] = field(default_factory=list)
    children: list["Node"] = field(default_factory=list)
    line: int = 0
    after: list[str] = field(default_factory=list)  # text lines below the children
    zoom: bool = False   # `Name >`: has its own drawing; drawn collapsed
    frame: bool = True   # False: no box of its own (a grouping the parser infers)


@dataclass
class Breakpoint:
    name: str
    width: int
    roots: list[Node] = field(default_factory=list)


HEAD = re.compile(r"^(?P<name>\"[^\"]*\"|[^\s|]+)?(?P<rest>[^|]*)(?:\|\s?(?P<text>.*))?$")


def _indent(raw: str, lineno: int) -> int:
    expanded = raw.replace("\t", "  ")
    spaces = len(expanded) - len(expanded.lstrip(" "))
    if spaces % 2:
        raise DrawError(f"line {lineno}: indent with two spaces per level (found {spaces})")
    return spaces // 2


def parse_outline(src: str) -> tuple[str | None, list[Breakpoint]]:
    title = None
    bps: list[Breakpoint] = []
    stack: list[tuple[int, Node]] = []
    for lineno, raw in enumerate(src.splitlines(), 1):
        if not raw.strip() or raw.strip().startswith("//"):
            continue
        s = raw.strip()
        if s.startswith("# ") and not bps:
            title = s[2:].strip()
            continue
        if s.startswith("@"):
            parts = s[1:].split()
            if not parts:
                raise DrawError(f"line {lineno}: a breakpoint needs a name, like @desktop 100")
            width = DEFAULT_WIDTH
            if len(parts) > 1:
                if not parts[1].isdigit():
                    raise DrawError(f"line {lineno}: breakpoint width must be a number of characters")
                width = int(parts[1])
            bps.append(Breakpoint(parts[0], width))
            stack = []
            continue
        if not bps:
            bps.append(Breakpoint("desktop", DEFAULT_WIDTH))
        depth = _indent(raw, lineno)
        if s.startswith("|"):
            if not stack:
                raise DrawError(f"line {lineno}: a | text line needs a box above it")
            # attach to the nearest box at depth-1 or shallower
            owner = None
            for d, n in reversed(stack):
                if d < depth:
                    owner = n
                    break
            if owner is None:
                owner = stack[-1][1]
            owner.text.append(s[1:].strip())
            continue
        m = HEAD.match(s)
        assert m is not None  # HEAD matches any line
        name = m.group("name")
        rest = (m.group("rest") or "").split()
        node = Node(name=None, line=lineno)
        if name == "row":
            node.row = True
            node.component = False
        elif name is not None:
            if name.startswith('"'):
                node.name, node.component = name.strip('"'), False
            else:
                node.name = name
                node.component = name[:1].isupper()
        if node.name and node.name[-1:] in (">", "▸") and len(node.name) > 1:
            node.name, node.zoom = node.name[:-1], True
            node.component = node.name[:1].isupper()
        for tok in rest:
            if tok in (">", "▸"):
                node.zoom = True
                continue
            if tok == "row":
                node.row = True
            elif re.fullmatch(r"\d+(\.\d+)?", tok):
                node.weight = float(tok)
                if node.weight <= 0:
                    raise DrawError(f"line {lineno}: a width share must be above 0")
            else:
                # extra words after the name are part of the label
                node.name = f"{node.name} {tok}" if node.name else tok
        if m.group("text"):
            node.text.append(m.group("text").strip())
        while stack and stack[-1][0] >= depth:
            stack.pop()
        if stack:
            parent_depth, parent = stack[-1]
            if depth != parent_depth + 1:
                raise DrawError(f"line {lineno}: indented two levels at once under line {parent.line}")
            parent.children.append(node)
        else:
            if depth != 0:
                raise DrawError(f"line {lineno}: the first box in a breakpoint can't be indented")
            bps[-1].roots.append(node)
        stack.append((depth, node))
    for bp in bps:
        if not bp.roots:
            raise DrawError(f"breakpoint @{bp.name} has no boxes")
    return title, bps


def _label(node: Node) -> str | None:
    if node.name is None:
        return None
    label = f"◆{node.name}" if node.component else node.name
    return f"{label} ▸" if node.zoom else label


def _split(total: int, weights: list[float]) -> list[int]:
    raw = [total * w / sum(weights) for w in weights]
    out = [int(x) for x in raw]
    # hand the leftover characters to the largest remainders
    for i in sorted(range(len(raw)), key=lambda i: raw[i] - out[i], reverse=True)[: total - sum(out)]:
        out[i] += 1
    return out


def render_box(node: Node, width: int) -> list[str]:
    if not node.frame:
        return _render_children(node, width) or [" " * width]
    inner = width - 2
    if inner < MIN_INNER:
        raise DrawError(f"line {node.line}: no room for {_label(node) or 'this box'} "
                        f"({width} characters); widen the breakpoint or give it a bigger share")
    content_w = inner - 2  # one space of padding each side
    body: list[str] = []
    label = _label(node)
    lines: list[str] = []
    if label:
        if STRICT_LABELS and len(label.split(" ")[0]) > content_w:
            raise DrawError(f"line {node.line}: no room for {label} ({width} characters)")
        lines += textwrap.wrap(label, content_w) or [label[:content_w]]
    for t in node.text:
        lines += textwrap.wrap(t, content_w) or [""]
    for ln in lines:
        body.append(" " + ln.ljust(content_w) + " ")
    if not node.zoom:  # a `Name >` box is drawn collapsed; its children are its own file
        body += [" " + ln + " " for ln in _render_children(node, content_w)]
        for t in node.after:
            body += [" " + ln.ljust(content_w) + " " for ln in textwrap.wrap(t, content_w) or [""]]
    if not body:
        body.append(" " * inner)
    return ["┌" + "─" * inner + "┐"] + ["│" + ln + "│" for ln in body] + ["└" + "─" * inner + "┘"]


def _render_children(node: Node, content_w: int) -> list[str]:
    """A box's children, as lines exactly content_w wide."""
    out: list[str] = []
    if not node.children:
        return out
    if node.row:
        for line in _wrap_row(node, content_w):
            n = len(line)
            widths = _fit(_split(content_w - (n - 1), [c.weight for c in line]),
                          [_min_width(c) for c in line])
            boxes = [render_box(c, w) for c, w in zip(line, widths)]
            h = max(len(b) for b in boxes)
            boxes = [_stretch(b, h, c.frame) for b, c in zip(boxes, line)]
            for i in range(h):
                out.append(" ".join(b[i] for b in boxes).ljust(content_w))
    else:
        for c in node.children:
            out += render_box(c, content_w)
    return out


def _fit(widths: list[int], mins: list[int]) -> list[int]:
    """Widths raised to each box's minimum where the total allows, taking the
    characters from the boxes with room to spare (widest first)."""
    total = sum(widths)
    if sum(mins) > total or all(w >= m for w, m in zip(widths, mins)):
        return widths
    out = [max(w, m) for w, m in zip(widths, mins)]
    while sum(out) > total:
        i = max(range(len(out)), key=lambda k: out[k] - mins[k])
        out[i] -= 1
    return out


def _min_width(node: Node) -> int:
    """The narrowest a box can be and still show its label on one line."""
    label = _label(node) or ""
    return max(MIN_INNER + 2, len(label) + 4)


def _wrap_row(node: Node, width: int) -> list[list[Node]]:
    """Split a row's children into lines that fit, like flex-wrap.

    A row that fits stays one line, exactly as before. A row too narrow for its
    children (a button row at phone width) wraps onto more lines, in order,
    instead of failing; the wrap is reported in WARNINGS.
    """
    kids = node.children
    widths = _split(width - (len(kids) - 1), [c.weight for c in kids])
    if all(w >= _min_width(c) for c, w in zip(kids, widths)):
        return [kids]
    lines: list[list[Node]] = [[]]
    used = 0
    for c in kids:
        need = min(_min_width(c), width)
        extra = need + (1 if lines[-1] else 0)
        if lines[-1] and used + extra > width:
            lines.append([])
            used, extra = 0, need
        lines[-1].append(c)
        used += extra
    WARNINGS.append(f"line {node.line}: {len(kids)} boxes didn't fit side by side in "
                    f"{width} characters; wrapped onto {len(lines)} lines. A builder will copy the wrap: "
                    f"widen the drawing, or build from `ophanic tell`")
    return lines


def _stretch(box: list[str], height: int, frame: bool = True) -> list[str]:
    if len(box) >= height:
        return box
    w = len(box[0])
    if not frame:
        return box + [" " * w] * (height - len(box))
    filler = "│" + " " * (w - 2) + "│"
    return box[:-1] + [filler] * (height - len(box)) + box[-1:]


def _render_bps(title: str | None, bps: list[Breakpoint]) -> str:
    out: list[str] = []
    if title:
        out += [f"# {title}", ""]
    for bp in bps:
        out.append(f"@{bp.name}")
        roots = bp.roots
        if len(roots) == 1:
            out += render_box(roots[0], bp.width)
        else:
            wrapper = Node(name=None, component=False, children=roots, line=roots[0].line)
            out += render_box(wrapper, bp.width)
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def _zoomed(nodes: list[Node]):
    """Every `Name >` node under nodes (and under those), outermost first."""
    for n in nodes:
        if n.zoom:
            yield n
        yield from _zoomed(n.children)


def render(src: str) -> str:
    WARNINGS.clear()
    title, bps = parse_outline(src)
    for bp in bps:
        for n in _zoomed(bp.roots):
            if n.children:
                WARNINGS.append(
                    f"line {n.line}: the boxes under {_label(n)} aren't drawn here (it has its own "
                    f"drawing); `ophanic draw --split DIR` writes them to {n.name}.oph")
    return _render_bps(title, bps)


def render_split(src: str, stem: str | None = None) -> dict[str, str]:
    """The outline as linked files: {filename: drawing}.

    The first entry is the parent, every `Name >` box collapsed; then one
    Name.oph per `Name >` box with indented children, drawn from those
    children at the same breakpoints and widths. Splits nest: a `Name >`
    inside a split-out box gets its own file too.
    """
    WARNINGS.clear()
    title, bps = parse_outline(src)
    parts: dict[str, list[Breakpoint]] = {}
    childless: dict[str, Node] = {}
    for bp in bps:
        seen: set[str] = set()
        for n in _zoomed(bp.roots):
            if not n.children:
                childless.setdefault(n.name or "", n)
                continue
            if n.name in seen:
                WARNINGS.append(f"line {n.line}: {_label(n)} is split out twice in @{bp.name}; "
                                f"the first one's children make {n.name}.oph")
                continue
            seen.add(n.name)
            root = Node(name=n.name, component=n.component, row=n.row, text=list(n.text),
                        children=n.children, line=n.line)
            parts.setdefault(n.name, []).append(Breakpoint(bp.name, bp.width, [root]))
    for name, n in childless.items():
        if name not in parts:
            WARNINGS.append(f"line {n.line}: {_label(n)} has nothing under it to split out; "
                            f"draw {name}.oph yourself (`ophanic check` flags it until then)")
    stem = stem or (re.sub(r"[^\w-]+", "-", title).strip("-").lower() if title else "overview")
    files = {f"{stem}.oph": _render_bps(title, bps)}
    for name, parts_bps in parts.items():
        files[f"{name}.oph"] = _render_bps(name, parts_bps)
    return files


def _check(text: str) -> None:
    from .parser import parse
    doc = parse(text)
    if not doc.breakpoints:
        raise DrawError("rendered drawing didn't parse into any breakpoint (this is a bug in draw)")


def draw(src: str, check: bool = True) -> str:
    """Render an outline to an Ophanic drawing; with check, prove it parses."""
    text = render(src)
    if check:
        _check(text)
    return text


def draw_split(src: str, stem: str | None = None, check: bool = True) -> dict[str, str]:
    """render_split, with every file proven to parse."""
    files = render_split(src, stem)
    if check:
        for text in files.values():
            _check(text)
    return files
