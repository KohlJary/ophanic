"""Nesting: drawings that refer to other drawings, and zooming between them.

SPEC.md's Component References and Level of Detail. A `◆Name` with a drawing
of its own is a reference to it; `@detail:Name` is a closer drawing of one
component. Together they let a big interface be a set of small drawings:
an overview with every busy region collapsed to one box, and one drawing per
region at the scale you work at (Dwarf Fortress z-levels: see the map, then
drop to the floor you're digging on).

Where `◆Name` finds its drawing, first hit wins:

0. in the same file: a `## ◆Name` section with a drawing under it
1. `Name.oph` next to the file (case, `-` and `_` ignored: `chat-view.oph`
   is ◆ChatView's)
2. `Name.oph` in the project's `layouts/`, walking up to the project root
3. a `## ◆Name` box in the component library's `layouts/library.oph`

A name whose drawing is the one being read (◆Card at the top of Card.oph)
is that drawing's subject, not a reference.
"""
from __future__ import annotations

import copy
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .lexer import segment_document
from .models import Direction, LayoutNode, NodeType, OphanicDocument
from .parser import parse

DRAWING_EXTS = (".oph", ".ophanic")
ZOOM = "▸"


def norm(name: str) -> str:
    """Name as a file stem compares: case, `-`, `_` and spaces ignored."""
    return re.sub(r"[-_\s]", "", name).lower()


def is_ref(node: LayoutNode) -> bool:
    return bool(node.name) and (node.type == NodeType.COMPONENT_REF or node.component)


@dataclass(frozen=True)
class Drawing:
    """Where a drawing lives: a file, or one `## ◆Name` section of a file."""

    path: Path
    section: str | None = None

    @property
    def key(self) -> tuple[str, str | None]:
        return (str(self.path.resolve()), self.section)

    def rel(self, base: Path) -> str:
        """The file's path relative to base (a directory), posix style."""
        return Path(os.path.relpath(self.path.resolve(), base.resolve())).as_posix()

    def label(self, base: Path | None = None) -> str:
        where = self.rel(base) if base else self.path.name
        return f"{where}#{self.section}" if self.section else where


@dataclass
class Loaded:
    path: Path
    text: str
    doc: OphanicDocument
    segments: object


@dataclass
class Resolver:
    """Finds and loads drawings, caching files and directory listings."""

    library_oph: Path | None = None
    files: dict[str, Loaded] = field(default_factory=dict)
    listings: dict[str, dict[str, Path]] = field(default_factory=dict)

    @classmethod
    def for_library(cls, lib) -> "Resolver":
        """A resolver that also looks in lib's library.oph (lib may be None)."""
        oph = None
        if lib is not None and getattr(lib, "location", None) is not None:
            from .library.core import LIBRARY_OPH
            cand = Path(lib.location).parent / LIBRARY_OPH
            oph = cand if cand.is_file() else None
        return cls(library_oph=oph)

    # ---- loading -------------------------------------------------------------

    def load(self, path: Path) -> Loaded:
        key = str(Path(path).resolve())
        if key not in self.files:
            text = Path(path).read_text(encoding="utf-8")
            self.files[key] = Loaded(Path(path), text, parse(text), segment_document(text))
        return self.files[key]

    def add(self, path: Path, doc: OphanicDocument, text: str | None = None) -> Loaded:
        """Register an already-parsed document (the file a command was given)."""
        key = str(Path(path).resolve())
        if text is None:
            text = Path(path).read_text(encoding="utf-8")
        self.files[key] = Loaded(Path(path), text, doc, segment_document(text))
        return self.files[key]

    def _listing(self, d: Path) -> dict[str, Path]:
        key = str(d)
        if key not in self.listings:
            out: dict[str, Path] = {}
            try:
                for p in sorted(d.iterdir()):
                    if p.suffix in DRAWING_EXTS and p.is_file():
                        out.setdefault(norm(p.stem), p)
            except OSError:
                pass
            self.listings[key] = out
        return self.listings[key]

    # ---- finding -------------------------------------------------------------

    def candidates(self, name: str, path: Path):
        """Every drawing ◆name could mean from path, in resolution order."""
        path = Path(path)
        n = norm(name)
        try:
            here = self.load(path)
            comp = next((c for c in here.doc.components if c.name == name and c.states), None)
            if comp is not None:
                yield Drawing(path, comp.name)
        except OSError:
            pass
        d = path.resolve().parent
        hit = self._listing(d).get(n)
        if hit is not None:
            yield Drawing(hit)
        for cand in [d, *d.parents]:
            lay = cand / "layouts"
            if lay.is_dir() and lay != d:
                hit = self._listing(lay).get(n)
                if hit is not None:
                    yield Drawing(hit)
            if (cand / ".git").exists():
                break
        if self.library_oph is not None:
            try:
                lib = self.load(self.library_oph)
            except OSError:
                return
            comp = next((c for c in lib.doc.components if c.name == name and c.states), None)
            if comp is not None:
                yield Drawing(self.library_oph, comp.name)

    def find(self, name: str, path: Path, current: Drawing | None = None) -> Drawing | None:
        """The drawing ◆name refers to from path, or None. current is the
        drawing being read: finding it means name is its subject."""
        current = current or Drawing(Path(path))
        for cand in self.candidates(name, path):
            if cand.key == current.key or (cand.section is None and current.section is None
                                           and cand.key[0] == current.key[0]):
                return None
            return cand
        return None

    # ---- reading a drawing ---------------------------------------------------

    def views(self, drawing: Drawing, breakpoint: str | None = None) -> list[tuple[str, LayoutNode]]:
        """(tag, root) for each breakpoint (or state) of a drawing; with
        breakpoint, the one by that name if it has one, else its first."""
        loaded = self.load(drawing.path)
        if drawing.section:
            comp = next((c for c in loaded.doc.components if c.name == drawing.section), None)
            views = list(comp.states.items()) if comp else []
        else:
            views = [(bp.breakpoint, bp.root) for bp in loaded.doc.breakpoints]
        if breakpoint is not None and views:
            for want in (breakpoint, "default"):
                match = [v for v in views if v[0] == want]
                if match:
                    return match[:1]
            return views[:1]
        return views

    def source(self, drawing: Drawing, tag: str) -> list[str]:
        """The drawing's own lines for one breakpoint or state, as written."""
        loaded = self.load(drawing.path)
        seg = loaded.segments
        if drawing.section:
            for comp in seg.components:
                if comp.name == drawing.section:
                    for st in comp.states:
                        if st.tag == tag:
                            return st.get_content()
            return []
        for bp in seg.breakpoints:
            if bp.name == tag and bp.diagrams:
                return bp.diagrams[0].get_content()
        return []


def _walk(node: LayoutNode):
    yield node
    for ch in node.children:
        yield from _walk(ch)


def _doc_views(doc: OphanicDocument, path: Path):
    """(drawing, tag, root) for every drawing in a document."""
    for bp in doc.breakpoints:
        yield Drawing(path), bp.breakpoint, bp.root
    for comp in doc.components:
        for tag, root in comp.states.items():
            yield Drawing(path, comp.name), tag, root
        for det in comp.details:
            yield Drawing(path, comp.name), f"detail:{det.name}", det.root


# ---- marking and expanding refs in the IR -----------------------------------

def mark_drawings(doc: OphanicDocument, path: Path, resolver: Resolver) -> list[LayoutNode]:
    """Mark every ◆Name with a drawing of its own: node.ref["drawing"] (the
    file, relative to this one's directory) and ["section"] for a `## ◆Name`
    section. Library fields already on the ref are kept. Returns the nodes
    marked `◆Name ▸` whose drawing wasn't found."""
    path = Path(path)
    base = path.resolve().parent
    if str(path.resolve()) not in resolver.files:
        resolver.add(path, doc)
    unresolved: list[LayoutNode] = []
    for current, _tag, root in _doc_views(doc, path):
        for node in _walk(root):
            if not is_ref(node):
                continue
            found = resolver.find(node.name, path, current)
            if found is None:
                if node.zoom and current.section != node.name and not (
                        current.section is None and norm(path.stem) == norm(node.name)):
                    unresolved.append(node)
                continue
            ref = dict(node.ref or {})
            ref["drawing"] = found.rel(base)
            if found.section:
                ref["section"] = found.section
            node.ref = ref
    return unresolved


def _inline(node: LayoutNode, root: LayoutNode) -> None:
    """Put a drawing's content under the box that refers to it."""
    if root.name == node.name and root.children:
        node.children = root.children
        node.direction = root.direction
        node.text = node.text or list(root.text)
    else:
        node.children = [root]
        node.direction = Direction.COLUMN
    node.type = NodeType.CONTAINER


def expand(doc: OphanicDocument, path: Path, resolver: Resolver, depth: int | None = None) -> list[str]:
    """Inline every resolved ◆Name's drawing under it, depth references deep
    (None: all the way). A box already drawn with content keeps it. Returns
    the cycles found ("A.oph → B.oph → A.oph"), which are left unexpanded and
    marked ref["cycle"]."""
    path = Path(path)
    if str(path.resolve()) not in resolver.files:
        resolver.add(path, doc)
    cycles: list[str] = []
    base = path.resolve().parent

    def visit(node, at: Path, current: Drawing, tag: str, hops: int, stack: list[Drawing]):
        found = resolver.find(node.name, at, current) if is_ref(node) else None
        if found is not None:
            ref = dict(node.ref or {})
            ref["drawing"] = found.rel(base)
            if found.section:
                ref["section"] = found.section
            node.ref = ref
            if not node.children and (depth is None or hops < depth):
                if any(found.key == s.key for s in stack):
                    trail = stack[[s.key for s in stack].index(found.key):] + [found]
                    cycles.append(" → ".join(s.label() for s in trail))
                    node.ref["cycle"] = True
                    return
                views = resolver.views(found, tag)
                if views:
                    sub_tag, sub_root = views[0]
                    sub_root = copy.deepcopy(_subject(sub_root, node.name))
                    visit(sub_root, found.path, found, sub_tag, hops + 1, stack + [found])
                    _inline(node, sub_root)
                return
        for ch in node.children:
            visit(ch, at, current, tag, hops, stack)

    for current, tag, root in _doc_views(doc, path):
        visit(root, path, current, tag, 0, [current])
    return cycles


# ---- zoom ---------------------------------------------------------------------

class ZoomError(ValueError):
    pass


def _count_boxes(node: LayoutNode) -> int:
    return sum(1 for n in _walk(node) if n is not node and not n.implicit)


@dataclass
class _Ctx:
    resolver: Resolver
    depth: int | None       # levels opened below the focus; None: as drawn
    follow: bool            # open references into their own drawings
    tag: str
    collapsed: list[tuple[str, bool]] = field(default_factory=list)  # (name, has own drawing)
    cycles: list[str] = field(default_factory=list)


def _to_outline(node: LayoutNode, at: Path, current: Drawing, level: int, ctx: _Ctx,
                stack: list[Drawing], weight: float = 1.0):
    """A parsed box as a draw.Node, with regions past the depth collapsed."""
    from .draw import Node

    if node.implicit:
        out = Node(name=None, component=False, frame=False, weight=weight,
                   row=node.direction == Direction.ROW)
        out.children = [_to_outline(c, at, current, _lv(c, level), ctx, stack, _w(c, node))
                        for c in node.children]
        return out
    found = ctx.resolver.find(node.name, at, current) if is_ref(node) else None
    has_own = found is not None
    name = node.name
    comp = is_ref(node)
    out = Node(name=name, component=comp, weight=weight, text=list(node.text),
               row=node.direction == Direction.ROW)
    region = bool(node.children) or has_own
    if not region:
        out.zoom = node.zoom
        return out
    open_here = ctx.depth is None or level <= ctx.depth
    if node.children and open_here:
        out.after = list(node.text_after)
        out.children = [_to_outline(c, at, current, _lv(c, level), ctx, stack, _w(c, node))
                        for c in node.children]
        return out
    if has_own and open_here and ctx.follow and level > 0:
        if any(found.key == s.key for s in stack):
            ctx.cycles.append(" → ".join(s.label() for s in stack + [found]))
        else:
            views = ctx.resolver.views(found, ctx.tag)
            if views:
                sub = _subject(views[0][1], node.name)
                if sub.name == node.name and sub.children:
                    out.row = sub.direction == Direction.ROW
                    out.text = out.text or list(sub.text)
                    kids = sub.children
                else:
                    kids = [sub]
                out.children = [_to_outline(c, found.path, found, _lv(c, level), ctx, stack + [found],
                                            _w(c, sub)) for c in kids]
                return out
    # collapsed: one labelled box
    out.zoom = has_own or node.zoom
    out.text = [f"… {_count_boxes(node)} boxes inside"] if node.children else []
    if name:
        ctx.collapsed.append((name, has_own))
    return out


def _lv(child: LayoutNode, level: int) -> int:
    """A child's level: one down if it's named; an unnamed box (a grouping)
    sits at its parent's level."""
    return level + 1 if child.name else level


def _w(child: LayoutNode, parent: LayoutNode) -> float:
    if parent.direction == Direction.ROW and child.width_proportion:
        return max(child.width_proportion.value, 0.01)
    return 1.0


def _render(outline, width: int) -> list[str]:
    """Draw at the screen width, wider if a label wouldn't fit unbroken."""
    from . import draw
    w = max(width, 40)
    draw.STRICT_LABELS = True
    try:
        while w < 240:
            try:
                return draw.render_box(outline, w)
            except draw.DrawError:
                w += 20
    finally:
        draw.STRICT_LABELS = False
    return draw.render_box(outline, w)


def _subject(root: LayoutNode, name: str) -> LayoutNode:
    """The box for ◆name in its own drawing: the root if it's ◆name, else
    the first ◆name inside (a drawing may show context around it), else the
    whole drawing."""
    if root.name == name:
        return root
    for n in _walk(root):
        if n.name == name and n.children:
            return n
    return root


def _screen(root: LayoutNode) -> int:
    return root.source_bounds.width if root.source_bounds else 80


def _find_inline(root: LayoutNode, name: str) -> LayoutNode | None:
    for n in _walk(root):
        if n.name and n.name.lower() == name.lower():
            return n
    return None


def _named_regions(root: LayoutNode) -> list[str]:
    out = []
    for n in _walk(root):
        if n.name and (n.children or is_ref(n)) and n.name not in out:
            out.append(n.name)
    return out


def zoom(path: Path, name: str | None = None, depth: int | None = None,
         breakpoint: str | None = None, resolver: Resolver | None = None) -> str:
    """The drawing of name as seen from path, or with no name the overview.

    Overview: each breakpoint's top level, every nested region collapsed to
    one labelled box (`◆Name ▸` when it has a drawing of its own); depth
    opens that many levels. Name: its @detail views, else its own drawing
    (as written), else the region as drawn inline in path, re-drawn at the
    full width; depth opens that many levels, following references.
    """
    path = Path(path)
    resolver = resolver or Resolver()
    here = resolver.load(path)
    out: list[str] = []
    footer: list[str] = []

    def pick(views):
        return [v for v in views if breakpoint is None or v[0] == breakpoint]

    if name is None:
        out += [f"# {path.name}: overview", ""]
        ctx_all = []
        views = pick([(bp.breakpoint, bp.root) for bp in here.doc.breakpoints])
        if not views:
            raise ZoomError(f"{path} has no breakpoint" + (f" @{breakpoint}" if breakpoint else ""))
        for tag, root in views:
            ctx = _Ctx(resolver, depth if depth is not None else 0, True, tag)
            out.append(f"@{tag}")
            out += _render(_to_outline(root, path, Drawing(path), 0, ctx, [Drawing(path)]), _screen(root))
            out.append("")
            ctx_all.append(ctx)
        own = sorted({n for c in ctx_all for n, has in c.collapsed if has})
        inline = sorted({n for c in ctx_all for n, has in c.collapsed if not has} - set(own))
        if own:
            footer.append("# ▸ has a drawing of its own: " + ", ".join(own))
        if inline:
            footer.append("# collapsed here: " + ", ".join(inline))
        if own or inline:
            footer.append(f"# open one: ophanic zoom {path.name} <Name> [--depth N]")
        for c in ctx_all:
            for cyc in c.cycles:
                footer.append(f"# cycle, not opened: {cyc}")
        return "\n".join(out + footer).rstrip() + "\n"

    # 1. detail views of name in this file
    for comp in here.doc.components:
        if comp.name.lower() == name.lower() and comp.details:
            segs = [d for d in here.segments.details if d.name.lower() == name.lower()]
            out += [f"# ◆{comp.name}: detail ({path.name})", ""]
            for seg in segs:
                head = f"@detail:{seg.name}"
                out += [head] + seg.diagram.get_content()
                out += [f"{k}: {v}" for k, v in seg.annotations.items()]
                out.append("")
            return "\n".join(out).rstrip() + "\n"

    # 2. its own drawing
    real = next((n for _, _, r in _doc_views(here.doc, path) for n in _walk(r)
                 if n.name and n.name.lower() == name.lower()), None)
    exact = real.name if real is not None else name
    found = resolver.find(exact, path)
    if found is not None:
        views = pick(resolver.views(found))
        if not views:
            raise ZoomError(f"{found.label()} has no breakpoint @{breakpoint}")
        out += [f"# ◆{exact} ({found.label(path.resolve().parent)})", ""]
        for tag, root in views:
            out.append(f"@{tag}")
            if depth is None:
                out += resolver.source(found, tag)
            else:
                ctx = _Ctx(resolver, depth, True, tag)
                out += _render(_to_outline(root, found.path, found, 0, ctx, [Drawing(path), found]),
                               _screen(root))
                footer += [f"# cycle, not opened: {c}" for c in ctx.cycles]
            out.append("")
        return "\n".join(out + footer).rstrip() + "\n"

    # 3. the region as drawn in this file (or in a drawing it refers to)
    hits = []
    for current, tag, root in _doc_views(here.doc, path):
        if current.section is not None:
            continue
        node = _find_inline(root, name)
        if node is not None:
            hits.append((current, tag, root, node))
    if not hits:
        # one hop down: inside the drawings this file refers to
        for current, tag, root in _doc_views(here.doc, path):
            for n in _walk(root):
                if not is_ref(n):
                    continue
                sub = resolver.find(n.name, path, current)
                if sub is None:
                    continue
                for sub_tag, sub_root in resolver.views(sub, tag):
                    node = _find_inline(sub_root, name)
                    if node is not None and (sub, sub_tag) not in [(h[0], h[1]) for h in hits]:
                        hits.append((sub, sub_tag, sub_root, node))
    hits = [h for h in hits if breakpoint is None or h[1] == breakpoint]
    if not hits:
        known = []
        for _, _, root in _doc_views(here.doc, path):
            known += [k for k in _named_regions(root) if k not in known]
        raise ZoomError(f"no ◆{name} in {path.name}" + (f" @{breakpoint}" if breakpoint else "")
                        + (f"; it has: {', '.join(known)}" if known else ""))
    seen_tags = set()
    collapsed: list[tuple[str, bool]] = []
    for current, tag, root, node in hits:
        if tag in seen_tags:
            continue
        seen_tags.add(tag)
        if not out:
            where = current.label(path.resolve().parent)
            out += [f"# ◆{node.name} (as drawn in {where})", ""]
        ctx = _Ctx(resolver, depth, depth is not None, tag)
        out.append(f"@{tag}")
        out += _render(_to_outline(node, current.path, current, 0, ctx, [current]), _screen(root))
        out.append("")
        footer += [f"# cycle, not opened: {c}" for c in ctx.cycles]
        collapsed += ctx.collapsed
    own = sorted({n for n, has in collapsed if has})
    if own:
        footer.append("# ▸ has a drawing of its own: " + ", ".join(own))
    return "\n".join(out + footer).rstrip() + "\n"
