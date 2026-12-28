"""ophanic edit: commands on an outline, and nothing the command didn't name moves."""
import pytest

from ophanic.cli import main
from ophanic.draw import DrawError, parse_outline
from ophanic.edit import edit, split_commands, to_outline

SRC = """# Inbox
@desktop 90
Top
body row
  Folders
  Mail 3 | newest first
  People
@phone 40
Top
Mail
People
"""


def body(out, bp="desktop"):
    part = out.split(f"@{bp}", 1)[1].split("\n@")[0]
    return [ln for ln in part.splitlines()[1:]]


def test_an_outline_survives_the_round_trip():
    src = SRC + '"Two words" row 2\n  | text\n  "Plain"\n  Card >\n'
    once = to_outline(*parse_outline(src))
    assert to_outline(*parse_outline(once)) == once
    assert parse_outline(once)[1][1].roots[-1].name == "Two words"


def test_move_within_a_row_keeps_everything_else():
    out = edit(SRC, ["move ◆people left of Folders"])
    assert body(out) == ["Top", "body row", "  People", "  Folders", "  Mail 3", "    | newest first"]
    assert body(out, "phone") == ["Top", "Mail", "People"]  # no Folders there, so nothing to do


def test_side_by_side_on_desktop_is_only_order_on_a_phone():
    out = edit(SRC, ["move Mail right of Top"])
    assert body(out)[:4] == ["row", "  Top", "  Mail 3", "    | newest first"]
    assert body(out, "phone") == ["Top", "Mail", "People"]


def test_stacking_inside_a_row_makes_a_group_with_the_old_share():
    out = edit(SRC, ["move People below Mail"])
    assert body(out)[2:] == ["  Folders", '  "" 3', "    Mail", "      | newest first", "    People"]
    back = edit(out, ["move People right of Folders"])
    assert '""' not in back and "  Mail 3" in body(back)


def test_add_size_swap_rename_text_remove():
    out = edit(SRC, ["@desktop add Search 2 | find it left of Folders", "size People 2", "swap Mail and Folders",
                     "rename Top to Header", "text Mail | oldest first", "@phone remove People"])
    assert body(out) == ["Header", "body row", "  Search 2", "    | find it", "  Mail 3", "    | oldest first", "  Folders", "  People 2"]
    assert body(out, "phone") == ["Header", "Mail", "  | oldest first"]


@pytest.mark.parametrize("bad, says", [
    ("remove Nope", "no box called Nope; there is"), ("move body into Mail", "inside"), ("move Mail", "say where"),
    ("add Mail above Top", "already has"), ("@tablet remove Top", "no @tablet"), ("explode Mail", "I know move"),
])
def test_a_bad_command_changes_nothing_and_says_why(tmp_path, capsys, bad, says):
    f = tmp_path / "inbox.outline"
    f.write_text(SRC)
    assert main(["edit", str(f), f"remove Top; {bad}" if "Top" not in bad else bad]) == 1
    assert says in capsys.readouterr().err and f.read_text() == SRC


def test_undo_walks_back(tmp_path, capsys):
    f = tmp_path / "inbox.outline"
    f.write_text(SRC)
    assert main(["edit", str(f), "remove People"]) == 0
    assert main(["edit", str(f), "remove Folders"]) == 0
    assert main(["edit", str(f), "undo"]) == 0 and "Folders" in f.read_text()
    assert main(["edit", str(f), "undo"]) == 0 and f.read_text() == SRC
    assert main(["edit", str(f), "undo"]) == 1


def test_two_boxes_with_one_name_is_not_a_guess():
    with pytest.raises(DrawError, match="2 boxes called Save"):
        edit("@d 60\nA\n  Save\nB\n  Save\n", ["remove Save"])


def test_a_whole_shell_line_counts_as_the_commands_in_it():
    text = "ophanic edit inbox.outline 'move A above B; size C 2'\nremove D"
    assert split_commands(text) == ["move A above B", "size C 2", "remove D"]


def test_sizing_a_stacked_box_does_the_rest_and_says_so(tmp_path, capsys):
    f = tmp_path / "inbox.outline"
    f.write_text(SRC)
    assert main(["edit", str(f), "size Top 2; remove People"]) == 0
    assert "did nothing" in capsys.readouterr().err and "People" not in f.read_text()


def test_size_reaches_the_unnamed_column_a_box_is_stacked_in():
    src = "@desktop 100\nBody row\n  Queue 25\n  Chat 50\n    Log\n    Reply\n"
    out = edit(src, ["add Filters above Queue", "size Queue 50", "remove Filters"])
    assert "Queue 50" in out
    # stacked in a named box: that box keeps its share, and the note says so
    assert "Chat 50" in edit(src, ["size Log 3"])


def test_a_box_answers_to_its_outline_line():
    src = "@desktop 100\nTop\nCards row\n  A\n  B\n"
    assert body(edit(src, ["move Cards row above Top"]))[0].startswith("Cards")
    assert "C" in edit(src, ["add C into Cards row"])
    with pytest.raises(Exception, match="no box called"):
        edit(src, ["remove Tables row"])
