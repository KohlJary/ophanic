"""Hierarchy building and direction inference for Ophanic."""

from __future__ import annotations

import re

from .models import BoundingBox, Direction, LayoutNode, NodeType, STYLE_PROPS
from .box_detector import DetectedBox

# Unicode box-drawing block (U+2500–U+257F)
BOX_DRAWING = frozenset(chr(c) for c in range(0x2500, 0x2580))


# A `prop:value` word. It's a style pair when the prop is one of
# STYLE_PROPS or the value starts with `$`; anything else (`Status:Active`,
# `12:30`, a URL) stays label text.
_PAIR_RE = re.compile(r"(?<!\S)([A-Za-z][\w-]*):(\S+)(?!\S)")


def split_style(line: str) -> tuple[str, list[tuple[str, str]]]:
    """Take `prop:$token` pairs out of a text line.

    Returns (text without the pairs, [(prop, value), ...]) with values as
    written (`$space-3`, or a literal the parser will reject).
    """
    pairs: list[tuple[str, str]] = []

    def take(m: re.Match[str]) -> str:
        prop, value = m.group(1), m.group(2)
        if prop in STYLE_PROPS or value.startswith("$"):
            pairs.append((prop, value))
            return ""
        return m.group(0)

    text = _PAIR_RE.sub(take, line)
    return text.strip(), pairs


def _strip_box_chars(line: str) -> str:
    return "".join(c for c in line if c not in BOX_DRAWING).strip()


def _first_text_line(
    content_lines: list[str], skip_rows: set[int] | None = None
) -> int | None:
    """Index of the first content line with text once box chars are gone."""
    for idx, line in enumerate(content_lines):
        if skip_rows and idx in skip_rows:
            continue
        if _strip_box_chars(line):
            return idx
    return None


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
        if other.bounds.contains(box.bounds):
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
    node_to_box: dict[int, DetectedBox] = {}
    root: LayoutNode | None = None

    for box in boxes:
        # Style pairs come out of the first text line before classifying,
        # so they never end up in a label's name
        raw_style: list[tuple[str, str]] = []
        style_row: int | None = None
        content = box.content
        idx = _first_text_line(box.content_lines)
        if idx is not None:
            text, raw_style = split_style(_strip_box_chars(box.content_lines[idx]))
            if raw_style:
                style_row = box.bounds.top + 1 + idx
                lines = list(box.content_lines)
                lines[idx] = text
                content = "\n".join(lines).strip()

        # Classify content
        node_type, name = classify_content(content)

        # Create node
        node = LayoutNode(
            type=node_type,
            name=name,
            source_bounds=box.bounds,
            raw_style=raw_style,
            style_row=style_row,
        )
        box_to_node[id(box)] = node
        node_to_box[id(node)] = box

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
        _finalize_node(root, node_to_box)

    return root


def _container_own_text(node: LayoutNode, box: DetectedBox) -> None:
    """Give a container its own first text line as its name and style.

    The container's own text is on rows no child box covers (a header line
    like `◆Card  pad:$space-3`); text inside the children is theirs.
    """
    node.name = None
    node.raw_style = []
    node.style_row = None
    child_rows: set[int] = set()
    for child in node.children:
        b = child.source_bounds
        if b is None:
            continue
        for row in range(b.top, b.bottom + 1):
            child_rows.add(row - box.bounds.top - 1)
    idx = _first_text_line(box.content_lines, skip_rows=child_rows)
    if idx is None:
        return
    text, pairs = split_style(_strip_box_chars(box.content_lines[idx]))
    if pairs:
        node.raw_style = pairs
        node.style_row = box.bounds.top + 1 + idx
    if text:
        _, node.name = classify_content(text)


def _finalize_node(
    node: LayoutNode, node_to_box: dict[int, DetectedBox] | None = None
) -> None:
    """Recursively set direction and sort children."""
    if not node.children:
        return

    # Nodes with children are always containers. Their content includes
    # nested boxes, so only the text outside the children is their own.
    node.type = NodeType.CONTAINER
    box = node_to_box.get(id(node)) if node_to_box else None
    if box is not None:
        _container_own_text(node, box)
    else:
        node.name = None

    # Infer direction from child arrangement (implicit rows from
    # _group_rows already have theirs)
    if node.direction is None:
        node.direction = infer_direction(node.children)

    # Sort children by position
    node.children = sort_children(node.children, node.direction)

    # A column whose children sit side by side in places (e.g. sidebar +
    # content under a header) gets each such band wrapped in an implicit row
    if node.direction == Direction.COLUMN:
        node.children = _group_rows(node.children)

    # Recurse
    for child in node.children:
        _finalize_node(child, node_to_box)


def _group_rows(children: list[LayoutNode]) -> list[LayoutNode]:
    """Wrap horizontally-adjacent children of a column into implicit rows.

    Children (already sorted top-to-bottom) are split into bands of
    vertically-overlapping boxes. A band with one child stays as-is; a band
    with several becomes a ROW container whose bounds span the band.
    """
    bands: list[list[LayoutNode]] = []
    band_bottom = -1
    for child in children:
        b = child.source_bounds
        if b is None:
            bands.append([child])
            band_bottom = -1
            continue
        if bands and band_bottom > b.top:
            bands[-1].append(child)
            band_bottom = max(band_bottom, b.bottom)
        else:
            bands.append([child])
            band_bottom = b.bottom

    if len(bands) == 1:
        # Everything overlaps (transitively): nothing to split, leave as-is
        return children

    grouped: list[LayoutNode] = []
    for band in bands:
        if len(band) == 1:
            grouped.append(band[0])
            continue
        bounds = [c.source_bounds for c in band]
        row = LayoutNode(
            type=NodeType.CONTAINER,
            direction=Direction.ROW,
            children=sort_children(band, Direction.ROW),
            source_bounds=BoundingBox(
                top=min(x.top for x in bounds),
                left=min(x.left for x in bounds),
                bottom=max(x.bottom for x in bounds),
                right=max(x.right for x in bounds),
            ),
        )
        grouped.append(row)
    return grouped
