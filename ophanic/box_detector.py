"""Box boundary detection for Ophanic diagrams."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from .models import BoundingBox

# Vertical wall characters, for content stripping and the right-edge check
VERTICAL = set("│├┤┼")

# Placeholder occupying the second display column of a wide character
WIDE_PAD = "\x00"


def align_wide_chars(lines: list[str]) -> list[str]:
    """Pad wide (2-column) characters so string index == display column.

    Diagrams are drawn to line up visually, so a line containing e.g. 📊
    has every border after it one index to the left of where it is on
    other lines. Padding fixes edge tracing; extract_content strips the pad.
    """
    return [
        "".join(
            c + WIDE_PAD if unicodedata.east_asian_width(c) in ("W", "F") else c
            for c in line
        )
        for line in lines
    ]


@dataclass
class DetectedBox:
    """A detected box with its bounds and content."""

    bounds: BoundingBox
    content: str  # Text content inside the box (excluding borders)
    content_lines: list[str]  # Individual lines of content


def char_at(lines: list[str], row: int, col: int) -> str:
    """Safely get character at position, returning empty string if out of bounds."""
    if row < 0 or row >= len(lines):
        return ""
    line = lines[row]
    if col < 0 or col >= len(line):
        return ""
    return line[col]


def verify_right_edge(lines: list[str], top_row: int, bottom_row: int, col: int) -> bool:
    """Verify that a valid right edge exists between corners.

    Handles lines shorter than expected (e.g., due to emoji display width).
    Searches within a small tolerance window for the edge character.
    """
    tolerance = 3  # Characters of tolerance for emoji/unicode width

    for row in range(top_row + 1, bottom_row):
        if row >= len(lines):
            return False

        line = lines[row]
        found = False

        # Search in a window around the expected column
        for check_col in range(max(0, col - tolerance), min(len(line), col + tolerance + 1)):
            if check_col < len(line) and line[check_col] in VERTICAL:
                found = True
                break

        if not found:
            # Also check if line ends with edge char (for short lines)
            if line and line[-1] in VERTICAL:
                found = True

        if not found:
            return False

    return True


def extract_content(lines: list[str], bounds: BoundingBox) -> tuple[str, list[str]]:
    """Extract text content from inside a box (excluding borders)."""
    content_lines = []

    for row in range(bounds.top + 1, bounds.bottom):
        if row >= len(lines):
            content_lines.append("")
            continue

        line = lines[row]
        # Extract content between left and right borders
        start = bounds.left + 1
        end = bounds.right

        if start < len(line):
            # Find actual content bounds (skip border chars)
            content = line[start:end] if end <= len(line) else line[start:]
            # Strip the border character if present at start/end
            if content and content[0] in VERTICAL:
                content = content[1:]
            if content and content[-1] in VERTICAL:
                content = content[:-1]
            content_lines.append(content)
        else:
            content_lines.append("")

    content_lines = [line.replace(WIDE_PAD, "") for line in content_lines]

    # Join and strip for single content string
    full_content = "\n".join(content_lines).strip()

    return full_content, content_lines


# Which way each wall character's arms point. A shared-wall grid is built
# from T-junctions and crosses, so cells are traced by arms, not by glyph.
ARMS_DOWN = set("┌┐┬├┤┼")
ARMS_UP = set("└┘┴├┤┼")
ARMS_RIGHT = set("┌└├┬┴┼")
ARMS_LEFT = set("┐┘┤┬┴┼")
CELL_TOP_LEFT = ARMS_DOWN & ARMS_RIGHT  # ┌ ├ ┬ ┼
CELL_TOP_RIGHT = ARMS_DOWN & ARMS_LEFT  # ┐ ┤ ┬ ┼
CELL_BOTTOM_LEFT = ARMS_UP & ARMS_RIGHT  # └ ├ ┴ ┼
CELL_BOTTOM_RIGHT = ARMS_UP & ARMS_LEFT  # ┘ ┤ ┴ ┼
H_WALL = set("─") | (ARMS_LEFT & ARMS_RIGHT)  # ─ ┬ ┴ ┼
V_WALL = set("│") | (ARMS_UP & ARMS_DOWN)  # │ ├ ┤ ┼


def _candidates_right(lines: list[str], row: int, col: int) -> list[int]:
    """Columns along a top edge, left to right, where a wall drops down."""
    found = []
    c = col + 1
    while True:
        ch = char_at(lines, row, c)
        if ch in CELL_TOP_RIGHT:
            found.append(c)
        elif ch not in H_WALL:
            break
        if ch == "┐":
            break
        c += 1
    return found


def _candidates_down(lines: list[str], row: int, col: int) -> list[int]:
    """Rows down a left edge, top to bottom, where a wall goes right."""
    found = []
    r = row + 1
    while True:
        ch = char_at(lines, r, col)
        if ch in CELL_BOTTOM_LEFT:
            found.append(r)
        elif ch not in V_WALL:
            break
        if ch == "└":
            break
        r += 1
    return found


def _is_cell(lines: list[str], top: int, left: int, bottom: int, right: int) -> bool:
    """True if the bottom and right walls of this rectangle are unbroken."""
    if char_at(lines, bottom, right) not in CELL_BOTTOM_RIGHT:
        return False
    if any(char_at(lines, bottom, c) not in H_WALL for c in range(left + 1, right)):
        return False
    return all(char_at(lines, r, right) in V_WALL for r in range(top + 1, bottom))


def trace_cell(lines: list[str], row: int, col: int) -> BoundingBox | None:
    """Trace the smallest closed rectangle whose top-left corner is here.

    Works for plain boxes and for each cell of a shared-wall grid: the top
    edge is followed to the first wall that drops down, the left edge to the
    first wall that goes right. If that rectangle doesn't close (a dangling
    divider), the next candidates are tried, smallest first.
    """
    rights = _candidates_right(lines, row, col)
    if not rights:
        return None
    bottoms = _candidates_down(lines, row, col)
    for right in rights:
        for bottom in bottoms:
            if _is_cell(lines, row, col, bottom, right):
                return BoundingBox(top=row, left=col, bottom=bottom, right=right)
    return None


def trace_frame(lines: list[str], row: int, col: int) -> BoundingBox | None:
    """Trace the outer frame of a box drawn from ┌ to ┘.

    Inner dividers (┬ ┴ ├ ┤ ┼) are walked through, so a shared-wall grid
    yields its whole outline here; its cells come from trace_cell.
    """
    c = col + 1
    while char_at(lines, row, c) in H_WALL:
        c += 1
    if char_at(lines, row, c) != "┐":
        return None
    right = c

    r = row + 1
    while char_at(lines, r, col) in V_WALL:
        r += 1
    if char_at(lines, r, col) != "└":
        return None
    bottom = r

    if char_at(lines, bottom, right) != "┘":
        return None
    if any(char_at(lines, bottom, x) not in H_WALL for x in range(col + 1, right)):
        return None
    # Right edge keeps the old tolerance for lines that drift (emoji width)
    if not verify_right_edge(lines, row, bottom, right):
        return None
    return BoundingBox(top=row, left=col, bottom=bottom, right=right)


def detect_boxes(lines: list[str]) -> list[DetectedBox]:
    """Detect all rectangular boxes in the diagram.

    Two passes over the same characters:
    - frames: every box drawn from ┌ to ┘, walking through inner dividers;
    - cells: from every corner that can start a rectangle (┌ ├ ┬ ┼), the
      smallest closed rectangle, so each cell of a shared-wall grid is
      its own box.
    A plain box is both a frame and a cell; duplicates are dropped.
    Returns boxes sorted by area (largest first).
    """
    lines = align_wide_chars(lines)
    seen: set[tuple[int, int, int, int]] = set()
    boxes: list[DetectedBox] = []

    def add(bounds: BoundingBox | None) -> None:
        if bounds is None:
            return
        key = (bounds.top, bounds.left, bounds.bottom, bounds.right)
        if key in seen:
            return
        seen.add(key)
        content, content_lines = extract_content(lines, bounds)
        boxes.append(DetectedBox(bounds=bounds, content=content, content_lines=content_lines))

    for row, line in enumerate(lines):
        for col, char in enumerate(line):
            if char == "┌":
                add(trace_frame(lines, row, col))
            if char in CELL_TOP_LEFT:
                add(trace_cell(lines, row, col))

    # Sort by area (largest first) for hierarchy building; ties top-left first
    boxes.sort(key=lambda b: (-b.bounds.area, b.bounds.top, b.bounds.left))

    return boxes
