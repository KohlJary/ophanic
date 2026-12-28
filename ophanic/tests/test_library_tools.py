"""The library in the toolchain: the files it writes, IR refs, check, generate,
draw, and the dupes report."""
import json

from ophanic.cli import main
from ophanic.library import load_library, scan, write_library
from ophanic.library.dupes import find_dupes
from ophanic.parser import parse, parse_file

CHAT = "# Chat\n@desktop 60\nChatView row\n  MessageCard 2\n  Sidebar 1\n    Button\n    Avatar\n"


def run(capsys, *args):
    code = main(list(args))
    out = capsys.readouterr()
    return code, out.out, out.err


def index(app, capsys, *extra):
    code, out, _ = run(capsys, "library", *extra)
    assert code == 0
    return out


# ---- library.json / library.md ------------------------------------------------

def test_library_writes_json_and_md(app, capsys):
    out = index(app, capsys)
    assert "Indexed 11 components (+1 local, defined in a file without an export) from 10 files" in out
    data = json.loads((app / "layouts" / "library.json").read_text())
    assert data["count"] == 12 and data["root"] == ".."
    assert next(c for c in data["components"] if c["name"] == "Helper")["export"] == "local"
    button = next(c for c in data["components"] if c["name"] == "Button")
    assert button["path"] == "src/components/Button.tsx" and button["export"] == "named"
    assert {"name": "variant", "optional": True, "type": "'primary' | 'ghost'"} in button["props"]
    md = (app / "layouts" / "library.md").read_text().splitlines()
    assert ("◆Button (src/components/Button.tsx) props: label, variant?, size?, onPress, "
            "...ButtonHTMLAttributes: The one button: primary or ghost.") in md
    assert "◆Avatar (src/components/Avatar.tsx, default) props: src, size?: A round picture of a person, " \
           "with their initials when there's no image." in md


def test_library_roundtrip_and_explicit_src(app, capsys):
    index(app, capsys, "src/components")
    lib = load_library(app / "layouts" / "library.json")
    assert lib.root == app.resolve()
    assert lib.get("Page") is None and lib.get("Button").path == "src/components/Button.tsx"


def test_rewrite_with_nothing_changed_is_byte_identical(app, capsys):
    index(app, capsys)
    before = {p.name: p.read_bytes() for p in (app / "layouts").iterdir()}
    out = index(app, capsys)
    assert "(unchanged)" in out
    assert before == {p.name: p.read_bytes() for p in (app / "layouts").iterdir()}


def test_drawings_only_where_simple(app, capsys):
    index(app, capsys, "--drawings")
    oph = (app / "layouts" / "library.oph").read_text()
    doc = parse(oph)
    names = {c.name for c in doc.components}
    assert {"ChatBubble", "Panel", "MessageItem"} <= names
    assert "◆Avatar" in oph and "Don't panic: {title}" in oph
    data = json.loads((app / "layouts" / "library.json").read_text())
    assert next(c for c in data["components"] if c["name"] == "ChatBubble")["drawing"].startswith("@default")


def test_drawing_skipped_when_unsure(tmp_path):
    (tmp_path / "L.tsx").write_text(
        "export function L({ xs }: { xs: string[] }) {\n  return <ul>{xs.map((x) => <li>{x}</li>)}</ul>;\n}\n")
    lib = scan([tmp_path], tmp_path)
    from ophanic.library.draws import drawing_for
    assert drawing_for(lib.components[0]) is None


# ---- IR refs --------------------------------------------------------------------

def test_parse_marks_library_refs(app, capsys):
    index(app, capsys)
    (app / "layouts" / "chat.oph").write_text(__import__("ophanic.draw", fromlist=["draw"]).draw(CHAT))
    code, out, _ = run(capsys, "parse", "layouts/chat.oph")
    assert code == 0
    layout = json.loads(out)["breakpoints"][0]["layout"]
    sidebar = layout["children"][1]
    button, avatar = sidebar["children"]
    assert button["ref"] == {"library": True, "path": "src/components/Button.tsx", "export": "named"}
    assert avatar["ref"]["export"] == "default"
    assert "ref" not in layout["children"][0]               # MessageCard isn't in the library
    code, out, _ = run(capsys, "parse", "layouts/chat.oph", "--no-library")
    assert '"ref"' not in out


def test_container_keeps_its_component_ref(app, capsys):
    from ophanic.library import mark_refs
    index(app, capsys)
    doc = parse(__import__("ophanic.draw", fromlist=["draw"]).draw("Panel\n  Button\n"))
    mark_refs(doc, load_library(app / "layouts" / "library.json"))
    root = doc.breakpoints[0].root
    assert root.name == "Panel" and root.ref["path"] == "src/components/Panel.tsx"


# ---- check --------------------------------------------------------------------

def test_check_suggests_near_matches(app, capsys):
    index(app, capsys)
    from ophanic.draw import draw
    (app / "layouts" / "chat.oph").write_text(draw(CHAT))
    code, out, _ = run(capsys, "check", "layouts/chat.oph")
    assert code == 0
    assert "2 in the library" in out
    line = next(ln for ln in out.splitlines() if "◆MessageCard" in ln)
    assert line.startswith("  ◆MessageCard: not in the library; you have ◆MessageItem (src/components/MessageItem.tsx)")
    assert "◆Sidebar: not in the library, and nothing close" in out
    code, _, _ = run(capsys, "check", "layouts/chat.oph", "--strict")
    assert code == 1


def test_check_strict_passes_when_all_reused_or_declared(app, capsys):
    index(app, capsys)
    from ophanic.draw import draw
    (app / "layouts" / "ok.oph").write_text(draw("Panel\n  Button\n  Avatar\n"))
    code, out, _ = run(capsys, "check", "layouts/ok.oph", "--strict")
    assert code == 0 and "3 in the library, 0 not" in out


def test_check_without_library_says_how(app, capsys, tmp_path):
    from ophanic.draw import draw
    (app / "x.oph").write_text(draw("Button\n"))
    code, _, err = run(capsys, "check", "x.oph")
    assert code == 1 and "ophanic library" in err


# ---- generate -------------------------------------------------------------------

def test_generate_imports_library_components(app, capsys):
    index(app, capsys)
    from ophanic.draw import draw
    (app / "layouts" / "chat.oph").write_text(draw(CHAT))
    (app / "gen").mkdir()
    code, _, _ = run(capsys, "generate", "layouts/chat.oph", "-o", "gen/Chat.jsx")
    assert code == 0
    js = (app / "gen" / "Chat.jsx").read_text()
    assert "import { Button } from '../src/components/Button';" in js
    assert "import Avatar from '../src/components/Avatar';" in js
    assert "// ◆MessageCard isn't in the component library" in js
    assert "function Button" not in js


def test_generate_does_not_scaffold_library_definitions(app, capsys):
    index(app, capsys)
    from ophanic.draw import draw
    text = draw("Page\n  Button\n") + "\n## ◆Button\n@default\n┌────────┐\n│ x      │\n└────────┘\n"
    (app / "layouts" / "p.oph").write_text(text)
    code, out, _ = run(capsys, "generate", "layouts/p.oph")
    assert code == 0
    assert "// ◆Button already exists; imported above, not scaffolded." in out
    assert "import { Button } from './src/components/Button';" in out


def test_generate_without_library_is_unchanged(capsys, tmp_path):
    from ophanic.draw import draw
    f = tmp_path / "x.oph"
    f.write_text(draw("Page\n  Button\n"))
    code, out, _ = run(capsys, "generate", str(f), "--no-library")
    assert code == 0 and "import {" not in out and "component library" not in out


# ---- draw -----------------------------------------------------------------------

def test_draw_reports_reuse(app, capsys):
    index(app, capsys)
    (app / "outline.txt").write_text(CHAT)
    code, _, err = run(capsys, "draw", "outline.txt", "-o", "layouts/chat.oph")
    assert code == 0
    assert "library: 2 reused (◆Button, ◆Avatar)" in err
    assert "◆MessageCard: not in the library; you have ◆MessageItem" in err
    assert parse_file(app / "layouts" / "chat.oph").breakpoints


# ---- dupes ----------------------------------------------------------------------

def test_dupes_finds_the_rebuilt_component(app):
    lib = scan([app / "src"], app)
    groups = find_dupes(lib)
    assert len(groups) == 1
    g = groups[0]
    assert {m["name"] for m in g["members"]} == {"MessageItem", "ChatBubble"}
    assert g["keeper"]["name"] == "MessageItem"               # imported once; ChatBubble never
    assert "props overlap (message, onReply)" in g["why"]


def test_dupes_ignores_siblings_with_different_contracts(tmp_path):
    (tmp_path / "A.tsx").write_text("export function UserPanel({ user }: { user: string }) { return <aside>{user}</aside>; }\n")
    (tmp_path / "B.tsx").write_text("export function BillingPanel({ invoices, onPay }: { invoices: string[]; onPay: () => void }) "
                                    "{ return <form><button onClick={onPay}>Pay</button></form>; }\n")
    assert find_dupes(scan([tmp_path], tmp_path)) == []


def test_dupes_cli_text_and_json_write_nothing(app, capsys):
    code, out, _ = run(capsys, "dupes")
    assert code == 0 and "◆MessageItem / ◆ChatBubble" in out and "<- keep (most imported, named export)" in out
    code, out, _ = run(capsys, "library", "--dupes", "--json")
    groups = json.loads(out)
    assert groups[0]["keeper"] == {"name": "MessageItem", "path": "src/components/MessageItem.tsx", "imported_by": 1,
                                  "export": "named",
                                  "props": "message: Message, onReply?: () => void, compact?: boolean"}
    assert not (app / "layouts").exists()


def test_library_writes_dupes_report(app, capsys):
    out = index(app, capsys)
    assert "1 group(s) look built more than once" in out
    md = (app / "layouts" / "library-dupes.md").read_text()
    assert "◆MessageItem / ◆ChatBubble" in md and "Keeper: ◆MessageItem" in md
