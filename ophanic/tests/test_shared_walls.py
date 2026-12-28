"""Shared-wall grids: boxes that share edges through ├ ┬ ┴ ┤ ┼.

Each cell of a grid is its own box, inside the grid's outer frame, and the
cells come out as nested rows and columns with proportions.
"""

from pathlib import Path

from ophanic import parse, parse_file
from ophanic.box_detector import detect_boxes
from ophanic.models import NodeType

FIXTURES = Path(__file__).parent / "fixtures"


def root_of(drawing: str):
    text = drawing.strip("\n") + "\n"
    if not text.startswith("@"):
        text = "@default\n" + text
    doc = parse(text)
    assert len(doc.breakpoints) == 1
    return doc.breakpoints[0].root


def shape(node):
    """Names for leaves, (direction, [children]) for containers."""
    if not node.children:
        return node.name
    return (node.direction.value, [shape(c) for c in node.children])


def bounds(node):
    b = node.source_bounds
    return (b.top, b.left, b.bottom, b.right)


def cells(drawing: str):
    """(top, left, bottom, right) of every detected box, sorted."""
    boxes = detect_boxes(drawing.strip("\n").split("\n"))
    return sorted((b.bounds.top, b.bounds.left, b.bounds.bottom, b.bounds.right) for b in boxes)


TWO_CELL_ROW = """
┌──────┬────────────┐
│ Left │ Right      │
└──────┴────────────┘
"""

GRID_2X2 = """
┌──────┬──────┐
│ A    │ B    │
├──────┼──────┤
│ C    │ D    │
└──────┴──────┘
"""

# SPEC.md, "Component References" (Page.ophanic)
HEADER_OVER_SPLIT = """
┌─────────────────────────────────────────────┐
│ ◆Navbar                                     │
├────────────┬────────────────────────────────┤
│ ◆Sidebar   │ ◆ContentArea                   │
└────────────┴────────────────────────────────┘
"""

# Outer plain box > shared-wall grid > a cell that holds a plain box which
# itself holds a shared-wall row
THREE_LEVELS = """
┌──────────────────────────────────────────┐
│ ┌─────────┬────────────────────────────┐ │
│ │ Nav     │ Header                     │ │
│ ├─────────┼────────────────────────────┤ │
│ │ Menu    │ ┌──────────┬─────────────┐ │ │
│ │         │ │ Chart    │ Table       │ │ │
│ │         │ └──────────┴─────────────┘ │ │
│ └─────────┴────────────────────────────┘ │
└──────────────────────────────────────────┘
"""

# Separate boxes beside and inside a grid
MIXED = """
┌──────────┐ ┌─────────────┬──────────────┐
│ Rail     │ │ Inbox       │ Thread       │
│          │ │             │ ┌──────────┐ │
│          │ │             │ │ Reply    │ │
│          │ │             │ └──────────┘ │
│          │ ├─────────────┴──────────────┤
│          │ │ Status                     │
└──────────┘ └────────────────────────────┘
"""


class TestTwoCellRow:
    def test_cells_detected(self):
        assert cells(TWO_CELL_ROW) == [(0, 0, 2, 7), (0, 0, 2, 20), (0, 7, 2, 20)]

    def test_tree(self):
        root = root_of(TWO_CELL_ROW)
        assert shape(root) == ("row", ["Left", "Right"])
        assert bounds(root) == (0, 0, 2, 20)

    def test_proportions(self):
        left, right = root_of(TWO_CELL_ROW).children
        assert left.width_proportion.char_count == 8
        assert right.width_proportion.char_count == 14
        assert left.width_proportion.value < right.width_proportion.value


class TestGrid2x2:
    def test_cells_detected(self):
        assert cells(GRID_2X2) == [
            (0, 0, 2, 7),
            (0, 0, 4, 14),
            (0, 7, 2, 14),
            (2, 0, 4, 7),
            (2, 7, 4, 14),
        ]

    def test_tree(self):
        assert shape(root_of(GRID_2X2)) == (
            "column",
            [("row", ["A", "B"]), ("row", ["C", "D"])],
        )

    def test_rows_split_evenly(self):
        top, bottom = root_of(GRID_2X2).children
        assert top.height_proportion.value == bottom.height_proportion.value


class TestHeaderOverSplit:
    def test_tree(self):
        root = root_of(HEADER_OVER_SPLIT)
        assert shape(root) == ("column", ["Navbar", ("row", ["Sidebar", "ContentArea"])])
        nav, split = root.children
        assert nav.type == NodeType.COMPONENT_REF
        assert bounds(nav) == (0, 0, 2, 46)
        side, content = split.children
        assert bounds(side) == (2, 0, 4, 13)
        assert bounds(content) == (2, 13, 4, 46)

    def test_proportions(self):
        side, content = root_of(HEADER_OVER_SPLIT).children[1].children
        assert side.width_proportion.char_count == 14
        assert content.width_proportion.char_count == 34

    def test_spec_responsive_desktop(self):
        """SPEC.md's responsive example: header, then sidebar | main with a
        nested plain box inside main."""
        root = root_of("""
@desktop
┌─────────────────────────────────────────────┐
│ NAVBAR                                      │
├────────────┬────────────────────────────────┤
│ SIDEBAR    │ MAIN                           │
│            │ ┌────────────────────────────┐ │
│            │ │ content                    │ │
│            │ └────────────────────────────┘ │
└────────────┴────────────────────────────────┘
""")
        assert shape(root) == ("column", ["NAVBAR", ("row", ["SIDEBAR", ("column", ["content"])])])

    def test_spec_responsive_mobile(self):
        root = root_of("""
@mobile
┌───────────────────┐
│ NAVBAR            │
├───────────────────┤
│ MAIN              │
│ ┌───────────────┐ │
│ │ content       │ │
│ └───────────────┘ │
├───────────────────┤
│ SIDEBAR           │
└───────────────────┘
""")
        assert shape(root) == ("column", ["NAVBAR", ("column", ["content"]), "SIDEBAR"])
        nav, main, side = root.children
        assert bounds(main) == (2, 0, 7, 20)
        assert main.height_proportion.value > nav.height_proportion.value


class TestThreeLevels:
    def test_tree(self):
        root = root_of(THREE_LEVELS)
        # outer plain box > grid frame > rows of cells; Main's cell holds a
        # plain box which holds the Chart | Table row
        grid = root.children[0]
        assert shape(root) == (
            "column",
            [
                (
                    "column",
                    [
                        ("row", ["Nav", "Header"]),
                        ("row", ["Menu", ("column", [("row", ["Chart", "Table"])])]),
                    ],
                )
            ],
        )
        assert bounds(grid) == (1, 2, 7, 41)
        inner = grid.children[1].children[1].children[0]
        assert bounds(inner) == (4, 14, 6, 39)
        chart, table = inner.children
        assert bounds(chart) == (4, 14, 6, 25)
        assert bounds(table) == (4, 25, 6, 39)
        assert chart.width_proportion.value < table.width_proportion.value


class TestMixed:
    def test_tree(self):
        root = root_of(MIXED)
        assert shape(root) == (
            "row",
            ["Rail", ("column", [("row", ["Inbox", ("column", ["Reply"])]), "Status"])],
        )

    def test_bounds(self):
        rail, grid = root_of(MIXED).children
        assert bounds(rail) == (0, 0, 7, 11)
        assert bounds(grid) == (0, 13, 7, 42)
        top, status = grid.children
        inbox, thread = top.children
        assert bounds(inbox) == (0, 13, 5, 27)
        assert bounds(thread) == (0, 27, 5, 42)
        assert bounds(status) == (5, 13, 7, 42)
        assert bounds(thread.children[0]) == (2, 29, 4, 40)


class TestFixtures:
    def test_responsive_fixture_reads_both_cells(self):
        doc = parse_file(FIXTURES / "responsive.oph")
        roots = {bp.breakpoint: bp.root for bp in doc.breakpoints}
        assert shape(roots["desktop"]) == ("row", ["SIDEBAR", "CONTENT"])
        assert shape(roots["mobile"]) == ("column", ["CONTENT", "SIDEBAR"])


class TestPlainBoxesUnchanged:
    def test_no_extra_boxes_for_plain_drawing(self):
        drawing = """
┌──────────────────┐
│ ┌──────┐ ┌─────┐ │
│ │ a    │ │ b   │ │
│ └──────┘ └─────┘ │
└──────────────────┘
"""
        assert len(cells(drawing)) == 3
        assert shape(root_of(drawing)) == ("row", ["a", "b"])
