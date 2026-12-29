from ophanic.cli import main
from ophanic.draw import WARNINGS, render
from ophanic.tell import tell

SRC = "@desktop 40\nTop\n  | hello\nBody row\n  Nav\n  Main 3\n    Cards row\n      Alpha\n      Bravo\n      Charlie\n      Delta\n"


def test_order_widths_and_text():
    out = tell(SRC)
    assert "The page: stacked, top to bottom, each the full width of the page: Top, then Body." in out
    assert "Nav (25% of the width), Main (75% of the width). Both stay" in out
    assert "Top shows: hello" in out and "Main contains only Cards." in out


def test_a_row_the_drawing_has_to_wrap_is_still_one_row():
    render(SRC)
    assert any("wrapped" in w and "ophanic tell" in w for w in WARNINGS)
    assert "Cards: four side by side in one single row, left to right: Alpha" in tell(SRC)


def test_unnamed_groups_and_breakpoints():
    out = tell("@desktop 60\nBody row\n  _\n    A\n    B\n  C\n@mobile 30\nA\nB\n")
    assert "@desktop" in out and "@mobile" in out


def test_cli(tmp_path, capsys):
    f = tmp_path / "p.outline"; f.write_text(SRC)
    assert main(["tell", str(f)]) in (0, None)
    assert "never wrap them" in capsys.readouterr().out
