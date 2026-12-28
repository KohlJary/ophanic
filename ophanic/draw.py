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
"""
from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass, field

DEFAULT_WIDTH = 100
MIN_INNER = 4
WARNINGS: list[str] = []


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
        for tok in rest:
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
    return f"◆{node.name}" if node.component else node.name


def _split(total: int, weights: list[float]) -> list[int]:
    raw = [total * w / sum(weights) for w in weights]
    out = [int(x) for x in raw]
    # hand the leftover characters to the largest remainders
    for i in sorted(range(len(raw)), key=lambda i: raw[i] - out[i], reverse=True)[: total - sum(out)]:
        out[i] += 1
    return out


def render_box(node: Node, width: int) -> list[str]:
    inner = width - 2
    if inner < MIN_INNER:
        raise DrawError(f"line {node.line}: no room for {_label(node) or 'this box'} "
                        f"({width} characters); widen the breakpoint or give it a bigger share")
    content_w = inner - 2  # one space of padding each side
    body: list[str] = []
    label = _label(node)
    lines: list[str] = []
    if label:
        lines += textwrap.wrap(label, content_w) or [label[:content_w]]
    for t in node.text:
        lines += textwrap.wrap(t, content_w) or [""]
    for ln in lines:
        body.append(" " + ln.ljust(content_w) + " ")
    if node.children:
        if node.row:
            for line in _wrap_row(node, content_w):
                n = len(line)
                widths = _split(content_w - (n - 1), [c.weight for c in line])
                boxes = [render_box(c, w) for c, w in zip(line, widths)]
                h = max(len(b) for b in boxes)
                boxes = [_stretch(b, h) for b in boxes]
                for i in range(h):
                    body.append(" " + " ".join(b[i] for b in boxes).ljust(content_w) + " ")
        else:
            for c in node.children:
                for ln in render_box(c, content_w):
                    body.append(" " + ln + " ")
    if not body:
        body.append(" " * inner)
    return ["┌" + "─" * inner + "┐"] + ["│" + ln + "│" for ln in body] + ["└" + "─" * inner + "┘"]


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
                    f"{width} characters; wrapped onto {len(lines)} lines")
    return lines


def _stretch(box: list[str], height: int) -> list[str]:
    if len(box) >= height:
        return box
    w = len(box[0])
    filler = "│" + " " * (w - 2) + "│"
    return box[:-1] + [filler] * (height - len(box)) + box[-1:]


def render(src: str) -> str:
    WARNINGS.clear()
    title, bps = parse_outline(src)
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


def draw(src: str, check: bool = True) -> str:
    """Render an outline to an Ophanic drawing; with check, prove it parses."""
    text = render(src)
    if check:
        from .parser import parse
        doc = parse(text)
        if not doc.breakpoints:
            raise DrawError("rendered drawing didn't parse into any breakpoint (this is a bug in draw)")
    return text
