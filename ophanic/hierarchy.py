"""Hierarchy building and direction inference for Ophanic."""

from __future__ import annotations

from .models import BoundingBox, Direction, LayoutNode, NodeType
from .box_detector import DetectedBox

# Unicode box-drawing block (U+2500–U+257F)
BOX_DRAWING = frozenset(chr(c) for c in range(0x2500, 0x2580))


def has_vertical_overlap(a: BoundingBox, b: BoundingBox) -> bool:
    """Check if two boxes share vertical space (overlap in rows)."""
    return not (a.bottom <= b.top or b.bottom <= a.top)


def has_horizontal_overlap(a: BoundingBox, b: BoundingBox) -> bool:
    """Check if two boxes share horizontal space (overlap in columns)."""
    return not (a.right <= b.left or b.right <= a.left)


def classify_content(content: str) -> tuple[NodeType, str | None]:
    """Determine the type and name from box content.

    Returns (type, name) where name is extracted label or component name.
    """
    stripped = content.strip()

    # Component reference: ◆ComponentName
    if "◆" in stripped:
        # Find the component name after ◆
        idx = stripped.index("◆")
        # Extract word after ◆
        rest = stripped[idx + 1 :]
        # Take first word (alphanumeric)
        name_chars = []
        for c in rest:
            if c.isalnum() or c == "_":
                name_chars.append(c)
            else:
                break
        if name_chars:
            return (NodeType.COMPONENT_REF, "".join(name_chars))

    # Empty content = container
    if not stripped:
        return (NodeType.CONTAINER, None)

    # Has meaningful text = label
    # Extract first significant word/phrase as name
    lines = stripped.split("\n")

    # Clean up the label (remove box chars, extra spaces). Fragments of
    # unclosed/undetected boxes inside this one shouldn't become the label,
    # so take the first line that still has text once box chars are gone.
    for line in lines:
        label = "".join(c for c in line if c not in BOX_DRAWING).strip()
        if label:
            return (NodeType.LABEL, label)

    return (NodeType.CONTAINER, None)


def _encloses(outer: BoundingBox, inner: BoundingBox) -> bool:
    """Containment that allows shared walls: a grid cell sits inside its
    frame even though it borrows the frame's edges."""
    return (
        outer != inner
        and outer.top <= inner.top
        and outer.left <= inner.left
        and outer.bottom >= inner.bottom
        and outer.right >= inner.right
    )


def find_parent(
    box: DetectedBox,
    all_boxes: list[DetectedBox],
    box_to_node: dict[int, LayoutNode],
) -> DetectedBox | None:
    """Find the smallest box that fully contains this box."""
    candidates = []

    for other in all_boxes:
        if other is box:
            continue
        if id(other) not in box_to_node:
            continue
        if _encloses(other.bounds, box.bounds):
            candidates.append(other)

    if not candidates:
        return None

    # Return smallest containing box
    return min(candidates, key=lambda b: b.bounds.area)


def infer_direction(children: list[LayoutNode]) -> Direction:
    """Determine if children are arranged horizontally or vertically.

    - If ALL children share vertical space (same row range) = ROW
    - If any children are stacked vertically (no overlap) = COLUMN

    This handles mixed arrangements by defaulting to COLUMN when
    children span multiple visual "rows".
    """
    if len(children) < 2:
        return Direction.COLUMN  # Default for 0-1 children

    bounds = [c.source_bounds for c in children if c.source_bounds]
    if len(bounds) < 2:
        return Direction.COLUMN

    # Check if ALL pairs of children share vertical space
    # If any pair doesn't overlap, we have vertical stacking
    for i, a in enumerate(bounds):
        for b in bounds[i + 1 :]:
            if not has_vertical_overlap(a, b):
                return Direction.COLUMN

    # All children share vertical space = horizontal row
    return Direction.ROW


def sort_children(children: list[LayoutNode], direction: Direction) -> list[LayoutNode]:
    """Sort children by position based on direction.

    ROW: sort left-to-right by left edge
    COLUMN: sort top-to-bottom by top edge
    """
    if not children:
        return children

    if direction == Direction.ROW:
        return sorted(
            children,
            key=lambda c: c.source_bounds.left if c.source_bounds else 0,
        )
    else:
        return sorted(
            children,
            key=lambda c: c.source_bounds.top if c.source_bounds else 0,
        )


def build_hierarchy(boxes: list[DetectedBox]) -> LayoutNode | None:
    """Build a layout tree from detected boxes.

    Uses spatial containment to determine parent-child relationships.
    Boxes are processed largest-first (already sorted by detect_boxes).
    """
    if not boxes:
        return None

    box_to_node: dict[int, LayoutNode] = {}
    root: LayoutNode | None = None

    for box in boxes:
        # Classify content
        node_type, name = classify_content(box.content)

        # Create node
        node = LayoutNode(
            type=node_type,
            name=name,
            source_bounds=box.bounds,
        )
        box_to_node[id(box)] = node

        # Find parent
        parent_box = find_parent(box, boxes, box_to_node)

        if parent_box is None:
            # This is the root (or a new root if we find multiple top-level boxes)
            if root is None:
                root = node
            else:
                # Multiple top-level boxes - create implicit root container
                if root.type != NodeType.CONTAINER or root.source_bounds is not None:
                    # Wrap existing root
                    new_root = LayoutNode(type=NodeType.CONTAINER)
                    new_root.children.append(root)
                    root = new_root
                root.children.append(node)
        else:
            # Add as child of parent
            parent_node = box_to_node[id(parent_box)]
            parent_node.children.append(node)
            # Parent becomes a container if it has children
            if parent_node.type == NodeType.LABEL:
                parent_node.type = NodeType.CONTAINER

    # Now infer directions and sort children
    if root:
        _finalize_node(root)

    return root


def _finalize_node(node: LayoutNode) -> None:
    """Recursively set direction and sort children."""
    if not node.children:
        return

    # Nodes with children are always containers
    # (their content includes nested boxes which shouldn't be classified)
    node.type = NodeType.CONTAINER
    node.name = None  # Clear any name from nested content

    # Guillotine-cut the children into nested rows and columns (implicit
    # containers from _partition already have their direction)
    if node.direction is None:
        node.direction, node.children = _partition(node.children)

    # Sort children by position
    node.children = sort_children(node.children, node.direction)

    # Recurse
    for child in node.children:
        _finalize_node(child)


def _bands(children: list[LayoutNode], axis: str) -> list[list[LayoutNode]]:
    """Split children into bands along an axis.

    axis "rows": bands of vertically-overlapping children, top to bottom.
    axis "cols": bands of horizontally-overlapping children, left to right.
    Children that only touch (a shared wall) fall in different bands.
    """
    if axis == "rows":
        lo, hi = (lambda b: b.top), (lambda b: b.bottom)
    else:
        lo, hi = (lambda b: b.left), (lambda b: b.right)
    ordered = sorted(children, key=lambda c: lo(c.source_bounds))
    bands: list[list[LayoutNode]] = []
    edge = None
    for child in ordered:
        b = child.source_bounds
        if bands and edge > lo(b):
            bands[-1].append(child)
            edge = max(edge, hi(b))
        else:
            bands.append([child])
            edge = hi(b)
    return bands


def _wrap(band: list[LayoutNode]) -> LayoutNode:
    """One band of a split: the child itself, or an implicit container."""
    if len(band) == 1:
        return band[0]
    direction, children = _partition(band)
    bounds = [c.source_bounds for c in band]
    return LayoutNode(
        type=NodeType.CONTAINER,
        direction=direction,
        children=children,
        source_bounds=BoundingBox(
            top=min(x.top for x in bounds),
            left=min(x.left for x in bounds),
            bottom=max(x.bottom for x in bounds),
            right=max(x.right for x in bounds),
        ),
    )


def _partition(children: list[LayoutNode]) -> tuple[Direction, list[LayoutNode]]:
    """Guillotine-cut children into nested rows and columns.

    First try horizontal cuts (a column of bands); if everything overlaps
    vertically, try vertical cuts (a row of bands). Each band with several
    children is cut again and becomes an implicit container. This is what
    turns a shared-wall grid (flat cells inside one frame) into a tree:
    sidebar | (main over (a | b)) comes out as ROW[sidebar, COLUMN[main,
    ROW[a, b]]].

    Children that can't be cut either way (overlapping boxes) stay flat.
    """
    if len(children) < 2 or any(c.source_bounds is None for c in children):
        direction = infer_direction(children)
        return direction, sort_children(children, direction)

    rows = _bands(children, "rows")
    if len(rows) > 1:
        return Direction.COLUMN, [_wrap(band) for band in rows]

    cols = _bands(children, "cols")
    if len(cols) > 1:
        return Direction.ROW, [_wrap(band) for band in cols]

    direction = infer_direction(children)
    return direction, sort_children(children, direction)
