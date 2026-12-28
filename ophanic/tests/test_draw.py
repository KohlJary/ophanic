"""ophanic draw: outline in, boxes out, and the boxes always parse."""
import pytest

from ophanic.draw import DrawError, draw, parse_outline, render
from ophanic.parser import parse


def walls_aligned(text: str) -> bool:
    """Every line of a breakpoint block has the same display width."""
    for block in text.split("\n@")[1:]:
        rows = [r for r in block.splitlines()[1:] if r.strip()]
        if len({len(r) for r in rows}) != 1:
            return False
    return True


def test_single_box():
    out = draw("Card")
    assert "◆Card" in out and walls_aligned(out)
    assert parse(out).breakpoints


def test_text_lines_and_lowercase_plain():
    out = draw("Card | hello\n  title\n  | more words")
    assert "hello" in out and "more words" in out
    assert "◆title" not in out and " title" in out


def test_row_widths_follow_shares():
    out = draw("@d 80\nrow\n  A 3\n  B 1")
    doc = parse(out)
    kids = doc.breakpoints[0].root.children
    a, b = (k.width_proportion.value for k in kids)
    assert a > 2.5 * b


def test_nested_row_in_column_parses():
    src = "# T\n@desktop 90\nView\n  Head\n  Main row\n    Side 1\n    Body 3\n      Card\n      Card\n@narrow 40\nView\n  Body"
    out = draw(src)
    assert out.startswith("# T") and "@desktop" in out and "@narrow" in out
    assert walls_aligned(out)
    assert len(parse(out).breakpoints) == 2


def test_rows_stretch_to_equal_height():
    out = draw("@d 60\nrow\n  Tall\n    A\n    B\n  Short")
    assert walls_aligned(out)


def test_long_text_wraps_inside_box():
    out = draw("@d 30\nBox | " + "word " * 30)
    assert walls_aligned(out)


@pytest.mark.parametrize("src,msg", [
    ("A\n   B", "two spaces"),
    ("A\n    B", "two levels"),
    ("  A", "can't be indented"),
    ("| orphan", "needs a box"),
    ("@d wide\nA", "number"),
    ("@d 40", "no boxes"),
])
def test_errors_name_the_problem(src, msg):
    with pytest.raises(DrawError, match=msg):
        draw(src)


def test_multiple_roots_get_wrapped():
    out = draw("A\nB")
    assert "◆A" in out and "◆B" in out and parse(out).breakpoints


def test_quoted_name_is_plain_text():
    assert "◆" not in render('"Just text"')


def test_default_breakpoint_and_width():
    title, bps = parse_outline("A")
    assert title is None and bps[0].name == "desktop" and bps[0].width == 100


def test_narrow_button_row_wraps_instead_of_failing():
    from ophanic import draw as d
    src = "@narrow 40\nToolbar row\n  ArchiveButton\n  DeleteButton\n  MarkUnreadButton\n  SnoozeButton"
    out = draw(src)
    assert walls_aligned(out) and parse(out).breakpoints
    for name in ("ArchiveButton", "DeleteButton", "MarkUnreadButton", "SnoozeButton"):
        assert "◆" + name in out
    assert d.WARNINGS and "wrapped" in d.WARNINGS[0]


def test_row_that_fits_is_unchanged():
    from ophanic import draw as d
    draw("@d 80\nrow\n  A\n  B")
    assert not d.WARNINGS


def test_still_errors_when_nothing_can_fit():
    with pytest.raises(DrawError, match="no room"):
        draw("@d 5\nA")
