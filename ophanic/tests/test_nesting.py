"""Nesting: ◆Name references to drawings of their own, @detail views, zoom,
`draw >` / --split, and check on a reference that doesn't resolve."""
import json
from pathlib import Path

import pytest

from ophanic.cli import main
from ophanic.draw import draw, draw_split, parse_outline
from ophanic.nest import Drawing, Resolver, expand, mark_drawings, zoom
from ophanic.parser import parse, parse_file

FIXTURES = Path(__file__).parent / "fixtures"


def oph(outline: str) -> str:
    return draw(outline)


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def proj(tmp_path):
    """A project: views/page.oph refers to Sidebar (next to it), Card (in
    layouts/ up the tree) and Avatar (only in library.oph)."""
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    write(root / "views" / "page.oph", oph("@desktop 80\nPage\n  Navbar\n  Main row\n    Sidebar 1\n    Content 3\n      Card\n      Avatar"))
    write(root / "views" / "sidebar.oph", oph("@desktop 40\nSidebar\n  nav-item\n  Card"))
    write(root / "layouts" / "Card.oph", oph("@desktop 40\nCard\n  Image\n  Title | subtitle"))
    write(root / "layouts" / "library.json", json.dumps({
        "format": 1, "root": "..", "components": [{"name": "Avatar", "path": "src/Avatar.tsx"}]}))
    write(root / "layouts" / "library.oph", "# Component library\n\n## ◆Avatar\n@default\n"
          + oph("@default 30\nAvatar\n  img").split("\n", 1)[1])
    return root


def resolver_for(root: Path) -> Resolver:
    return Resolver(library_oph=root / "layouts" / "library.oph")


def nodes(node):
    yield node
    for c in node.children:
        yield from nodes(c)


def by_name(doc, name):
    return next(n for bp in doc.breakpoints for n in nodes(bp.root) if n.name == name)


# ---- resolution ----------------------------------------------------------------

def test_resolution_order(proj):
    r = resolver_for(proj)
    page = proj / "views" / "page.oph"
    assert r.find("Sidebar", page).path.name == "sidebar.oph"       # next to the file, any case
    assert r.find("Card", page).path == proj / "layouts" / "Card.oph"  # layouts/, walking up
    av = r.find("Avatar", page)
    assert av.path.name == "library.oph" and av.section == "Avatar"  # the library's boxes
    assert r.find("Navbar", page) is None
    # next to the file beats layouts/
    write(proj / "views" / "card.oph", oph("Card\n  local"))
    assert Resolver().find("Card", page).path.name == "card.oph"
    # a file is its own subject, not a reference to itself
    assert r.find("Card", proj / "layouts" / "Card.oph") is None
    # a `## ◆Name` section in the same file beats everything
    same = write(proj / "views" / "both.oph", oph("Page\n  Card") + "\n## ◆Card\n@default\n"
                 + oph("Card\n  inline").split("\n", 1)[1])
    got = r.find("Card", same)
    assert got.path == same and got.section == "Card"


def test_kebab_case_file_names_resolve(tmp_path):
    write(tmp_path / "chat-view.oph", oph("ChatView\n  List"))
    page = write(tmp_path / "app.oph", oph("App\n  ChatView"))
    assert Resolver().find("ChatView", page).path.name == "chat-view.oph"


def test_ir_marks_resolved_refs_and_keeps_library_fields(proj, capsys):
    page = proj / "views" / "page.oph"
    assert main(["parse", str(page)]) == 0
    ir = json.loads(capsys.readouterr().out)
    refs = {}

    def walk(n):
        if "ref" in n:
            refs[n["name"]] = n["ref"]
        for c in n.get("children", []):
            walk(c)
    walk(ir["breakpoints"][0]["layout"])
    assert refs["Sidebar"] == {"drawing": "sidebar.oph"}
    assert refs["Card"] == {"drawing": "../layouts/Card.oph"}
    assert refs["Avatar"]["library"] is True and refs["Avatar"]["path"] == "src/Avatar.tsx"
    assert refs["Avatar"]["drawing"] == "../layouts/library.oph" and refs["Avatar"]["section"] == "Avatar"
    assert "Navbar" not in refs


def test_flat_drawings_parse_exactly_as_before():
    """No refs to resolve, no @detail: the IR is what it always was."""
    for name in ("simple.oph", "nested.oph", "responsive.oph"):
        path = FIXTURES / name
        doc = parse_file(path)
        before = doc.to_json()
        mark_drawings(doc, path, Resolver())
        expand(doc, path, Resolver())
        assert doc.to_json() == before
        assert '"zoom"' not in before and '"details"' not in before


# ---- expand ----------------------------------------------------------------------

def test_expand_with_depth(proj, capsys):
    page = proj / "views" / "page.oph"
    doc = parse_file(page)
    assert expand(doc, page, resolver_for(proj), depth=1) == []
    side = by_name(doc, "Sidebar")
    assert [c.name for c in side.children] == ["nav-item", "Card"]
    inner_card = side.children[1]
    assert inner_card.children == [] and inner_card.ref["drawing"] == "../layouts/Card.oph"
    doc = parse_file(page)
    expand(doc, page, resolver_for(proj))
    inner_card = by_name(doc, "Sidebar").children[1]
    assert [c.name for c in inner_card.children] == ["Image", "Title"]
    # the CLI flag
    assert main(["parse", str(page), "--expand", "1", "--no-library"]) == 0
    assert '"nav-item"' in capsys.readouterr().out
    assert main(["parse", str(page), "--no-library"]) == 0
    assert '"nav-item"' not in capsys.readouterr().out   # off by default


def test_expand_detects_cycles(tmp_path, capsys):
    a = write(tmp_path / "A.oph", oph("A\n  B"))
    write(tmp_path / "B.oph", oph("B\n  A"))
    doc = parse_file(a)
    cycles = expand(doc, a, Resolver())
    assert cycles == ["A.oph → B.oph → A.oph"]
    b = by_name(doc, "B")
    inner_a = next(n for n in nodes(b) if n.name == "A")
    assert inner_a.ref["cycle"] is True and not inner_a.children
    assert main(["parse", str(a), "--expand", "--no-library"]) == 0
    assert "cycle, not expanded: A.oph → B.oph → A.oph" in capsys.readouterr().err


# ---- @detail ---------------------------------------------------------------------

SPEC_CARD = """# Card.ophanic

@layout
┌───────────────────────────┐
│ ┌─────────┐ ┌───────────┐ │
│ │ ◆Image  │ │ ◆Text     │ │
│ └─────────┘ └───────────┘ │
└───────────────────────────┘

@detail:Image
┌────────────────────────────┐
│                            │
│            🖼              │
│                            │
└────────────────────────────┘
aspect: 16:9
border-radius: 8px
"""


def test_detail_parses_with_annotations():
    doc = parse(SPEC_CARD)
    assert [bp.breakpoint for bp in doc.breakpoints] == ["layout"]   # not a breakpoint
    comp = next(c for c in doc.components if c.name == "Image")
    assert comp.states == {} and len(comp.details) == 1
    det = comp.details[0]
    assert det.annotations == {"aspect": "16:9", "border-radius": "8px"}
    ir = doc.to_dict()["components"][0]
    assert ir["name"] == "Image" and ir["details"][0]["annotations"]["aspect"] == "16:9"
    assert ir["details"][0]["layout"]["type"] == "label"


def test_detail_inside_a_component_section():
    text = "## ◆Card\n@default\n" + oph("Card\n  Image").split("\n", 1)[1] + "\n@detail:Image\n" \
        + oph("Picture | big").split("\n", 1)[1] + "\nradius: 8px\n\n@hover\n" + oph("Card\n  Image").split("\n", 1)[1]
    doc = parse(text)
    card = next(c for c in doc.components if c.name == "Card")
    assert set(card.states) == {"default", "hover"}            # @hover still a state of Card
    img = next(c for c in doc.components if c.name == "Image")
    assert img.details[0].within == "Card" and img.details[0].annotations == {"radius": "8px"}


# ---- zoom ------------------------------------------------------------------------

PLANS = """# Plans
@desktop 90
PlansView
  Header | Plans
  row
    Board 2
      NeedsYou | asks
      EpicGrid
        EpicCard
        EpicCard
    HouseChat 1
      Thread
      Composer
"""


def test_zoom_overview_collapses_nested_regions(tmp_path, capsys):
    f = write(tmp_path / "plans.oph", oph(PLANS))
    write(tmp_path / "board.oph", oph("@desktop 60\nBoard\n  NeedsYou\n  EpicGrid"))
    out = zoom(f)
    assert "◆Board ▸" in out                # has a drawing of its own
    assert "◆HouseChat" in out and "◆HouseChat ▸" not in out
    assert "◆Thread" not in out and "◆EpicCard" not in out and "◆NeedsYou" not in out
    assert "boxes inside" in out
    assert "▸ has a drawing of its own: Board" in out
    doc = parse(out)                        # the overview is itself a drawing
    assert by_name(doc, "Board").zoom
    # --depth opens levels, following the reference into board.oph
    deeper = zoom(f, depth=1)
    assert "◆NeedsYou" in deeper and "◆Thread" in deeper
    assert main(["zoom", str(f), "--no-library"]) == 0
    assert "◆Board ▸" in capsys.readouterr().out


def test_zoom_name(tmp_path, capsys):
    f = write(tmp_path / "plans.oph", oph(PLANS))
    # inline region, redrawn at the full width
    out = zoom(f, "housechat")
    assert out.startswith("# ◆HouseChat (as drawn in plans.oph)")
    assert "◆Thread" in out and "◆Composer" in out and "◆Board" not in out
    assert len(out.splitlines()[3]) == 90
    # its own drawing wins, printed as written
    board = write(tmp_path / "Board.oph", oph("@desktop 60\nBoard\n  NeedsYou | own drawing"))
    out = zoom(f, "Board")
    assert "own drawing" in out and "(Board.oph)" in out
    assert parse_file(board).breakpoints[0].root.source_bounds.width == 60
    # a @detail view comes first
    write(tmp_path / "card.oph", SPEC_CARD)
    out = zoom(tmp_path / "card.oph", "Image")
    assert "@detail:Image" in out and "aspect: 16:9" in out
    # unknown names say what there is
    assert main(["zoom", str(f), "Nope", "--no-library"]) == 1
    err = capsys.readouterr().err
    assert "no ◆Nope" in err and "Board" in err


def test_zoom_depth_crosses_files_and_stops_at_cycles(tmp_path):
    a = write(tmp_path / "A.oph", oph("@desktop 60\nTop\n  A\n    B"))
    write(tmp_path / "B.oph", oph("@desktop 60\nB\n  Leaf\n  A"))
    out = zoom(a, depth=5)
    assert "◆Leaf" in out and "cycle, not opened" in out


# ---- draw > and --split ------------------------------------------------------------

OUTLINE = """# Page
@desktop 80
Page
  Navbar
  row
    Sidebar > 1
      NavItem
      Card
    Content ▸ 3
      Card >
        Image
        Title
"""


def test_draw_gt_collapses_the_box():
    _, bps = parse_outline(OUTLINE)
    out = draw(OUTLINE)
    assert "◆Sidebar ▸" in out and "◆Content ▸" in out
    assert "◆NavItem" not in out and "◆Image" not in out
    doc = parse(out)
    assert by_name(doc, "Sidebar").zoom and by_name(doc, "Content").zoom
    # `Name>` with no space works too
    assert "◆Side ▸" in draw("Page\n  Side>")


def test_draw_split_writes_linked_files(tmp_path, capsys):
    files = draw_split(OUTLINE)
    assert list(files) == ["page.oph", "Sidebar.oph", "Content.oph", "Card.oph"]
    assert "◆NavItem" in files["Sidebar.oph"] and "◆Card ▸" in files["Content.oph"]
    assert "◆Image" in files["Card.oph"]
    src = write(tmp_path / "page.txt", OUTLINE)
    out_dir = tmp_path / "layouts"
    assert main(["draw", str(src), "--split", str(out_dir), "--no-check"]) == 0
    written = sorted(p.name for p in out_dir.iterdir())
    assert written == ["Card.oph", "Content.oph", "Sidebar.oph", "page.oph"]
    # the set is linked: every ▸ resolves, and zoom walks it
    doc = parse_file(out_dir / "page.oph")
    assert mark_drawings(doc, out_dir / "page.oph", Resolver()) == []
    assert "◆Image" in zoom(out_dir / "page.oph", depth=3)


# ---- check ------------------------------------------------------------------------

def test_check_flags_unresolved_refs(tmp_path, capsys):
    (tmp_path / ".git").mkdir()
    write(tmp_path / "layouts" / "library.json", json.dumps({"format": 1, "root": "..", "components": []}))
    f = write(tmp_path / "layouts" / "page.oph", draw("Page\n  Sidebar >\n  Content >"))
    write(tmp_path / "layouts" / "content.oph", oph("Content\n  Body"))
    assert main(["check", str(f)]) == 0
    out = capsys.readouterr().out
    assert "◆Sidebar ▸: has no drawing of its own" in out
    assert "◆Content ▸" not in out
    assert main(["check", str(f), "--strict"]) == 1
    capsys.readouterr()
    assert main(["check", str(f), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["unresolved"] == ["Sidebar"]
    # a file's own subject marked ▸ isn't a broken link
    own = write(tmp_path / "layouts" / "Sidebar.oph", draw("Sidebar >"))
    assert mark_drawings(parse_file(own), own, Resolver()) == []


def test_drawing_labels():
    d = Drawing(Path("/x/layouts/library.oph"), "Card")
    assert d.label() == "library.oph#Card"


def test_a_ref_opens_its_subject_not_the_context_around_it(tmp_path):
    """daemon-room.oph draws the DM beside ◆DaemonRoom for context; opening
    ◆DaemonRoom from chat.oph shows the room, not the DM again."""
    chat = write(tmp_path / "chat.oph", oph("@desktop 80\nChat row\n  Messages 3\n  DaemonRoom 1"))
    write(tmp_path / "daemon-room.oph", oph("@desktop 80\nrow\n  \"the DM, for context\"\n  DaemonRoom\n    Face\n    Tabs"))
    out = zoom(chat, depth=1)
    assert "◆Face" in out and "for context" not in out
    doc = parse_file(chat)
    expand(doc, chat, Resolver())
    assert [c.name for c in by_name(doc, "DaemonRoom").children] == ["Face", "Tabs"]
