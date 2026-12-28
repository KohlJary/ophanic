"""The scanner: exported React components, their props and purpose."""
from pathlib import Path

from ophanic.library import scan
from ophanic.library.jsscan import mask, match
from ophanic.library.react import Project, scan_file

from .conftest import FIXTURE_APP


def lib_of(root=FIXTURE_APP, **kw):
    return scan([root / "src"], root, **kw)


def props(c):
    return {p.name: p for p in c.props}


def scan_text(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text)
    return scan_file(Project([tmp_path]), p, name)


# ---- the lexer --------------------------------------------------------------

def test_mask_keeps_length_and_lines():
    src = "const a = 'x{'; // }\nconst b = `t ${c} {`; /* { */\n"
    m = mask(src)
    assert len(m) == len(src) and m.count("\n") == src.count("\n")
    assert m.count("{") - m.count("}") == 0  # only ${c} survives, balanced


def test_mask_jsx_apostrophe_is_text():
    src = "<p>Don't panic {x}</p>; const s = 'a';"
    m = mask(src)
    assert "Don't panic {x}" in m  # not swallowed as a string
    assert "const s = ' ';" in m


def test_mask_regex_and_url_in_string():
    src = "const re = /[\"'{]/g; const u = 'https://x.y/{z}'; f({})"
    m = mask(src)
    o = m.index("f(") + 1
    assert match(m, o) == len(src) - 1


# ---- what gets found ----------------------------------------------------------

def test_finds_every_export_form():
    lib = lib_of()
    by = {c.name: c for c in lib.reusable}
    assert set(by) == {"Avatar", "Button", "Card", "ChatBubble", "Legacy", "MessageItem", "Page",
                       "Panel", "SettingsPanel", "TextInput", "Other"}
    assert by["Button"].kind == "function" and by["Button"].export == "named"
    assert by["MessageItem"].kind == "arrow"
    assert by["Other"].kind == "arrow"              # expression body: () => <Button />
    assert by["TextInput"].kind == "forwardRef"
    assert by["Avatar"].export == "default"
    assert by["Card"].export == "default"          # export default memo(Card)
    assert by["Legacy"].kind == "class" and by["Legacy"].export == "default"


def test_skips_non_components_and_private_ones():
    lib = lib_of()
    names = {c.name for c in lib.components}
    assert "usePanel" not in names and "LIMIT" not in names
    helper = next(c for c in lib.components if c.name == "Helper")   # not exported: indexed, marked local
    assert helper.export == "local" and "Helper" not in lib.by_name()
    assert {c.name for c in lib.local} == {"Helper"}


def test_ignores_vendor_build_tests_and_stories():
    names = {c.name for c in lib_of().components}
    assert not names & {"Foo", "Bar", "ButtonTestHarness", "ButtonStory", "TestThing"}
    more = {c.name for c in lib_of(include_tests=True, include_stories=True).components}
    assert {"ButtonTestHarness", "ButtonStory", "TestThing"} <= more
    assert not more & {"Foo", "Bar"}               # node_modules and dist stay out


def test_props_from_interface_with_jsdoc_and_extends():
    b = {c.name: c for c in lib_of().components}["Button"]
    p = props(b)
    assert list(p) == ["label", "variant", "size", "onPress"]
    assert not p["label"].optional and p["variant"].optional
    assert p["variant"].type == "'primary' | 'ghost'"
    assert p["onPress"].type == "(e: { x: number }) => void"
    assert b.extends == ["React.ButtonHTMLAttributes<HTMLButtonElement>"]


def test_props_from_imported_type_and_defaults():
    m = {c.name: c for c in lib_of().components}["MessageItem"]
    p = props(m)
    assert list(p) == ["message", "onReply", "compact"]
    assert p["compact"].optional and p["onReply"].optional and not p["message"].optional


def test_props_inline_forwardref_class_and_memo():
    by = {c.name: c for c in lib_of().components}
    assert list(props(by["Avatar"])) == ["src", "size"] and props(by["Avatar"])["size"].optional
    assert list(props(by["TextInput"])) == ["value", "onChange", "placeholder"]
    assert list(props(by["Legacy"])) == ["title", "body"]         # this.props usage
    assert list(props(by["Card"])) == ["title", "children"]
    assert list(props(by["SettingsPanel"])) == ["userId"]


def test_purpose_from_jsdoc_comment_or_derived():
    by = {c.name: c for c in lib_of().components}
    assert by["Button"].purpose == "The one button: primary or ghost."
    assert by["Button"].purpose_source == "comment"
    assert by["Avatar"].purpose.startswith("A round picture of a person")
    assert by["TextInput"].purpose == "A text field that forwards its ref to the input."
    assert by["ChatBubble"].purpose_source == "derived"
    assert by["ChatBubble"].purpose == "Chat bubble: Avatar, Button"
    assert "SPDX" not in by["Button"].purpose


def test_record_props_never_borrow_an_unrelated_type(tmp_path):
    (tmp_path / "other.ts").write_text("export type Record = { wrong: string };\n")
    comps = scan_text(tmp_path, "Inline.tsx",
                      "export function Inline(props: Record<string, unknown>) {\n"
                      "  const { slug, onClick } = props as unknown as { slug: string; onClick?: () => void };\n"
                      "  return <a onClick={onClick}>{slug}</a>;\n}\n")
    assert [p.name for p in comps[0].props] == ["slug", "onClick"]
    assert comps[0].props[1].optional


def test_export_list_rename_and_file_comment(tmp_path):
    comps = scan_text(tmp_path, "Widget.tsx",
                      "import React from 'react';\n\n/**\n * The widget shelf.\n */\n\n"
                      "function Widget({ a }: { a: string }) { return <div>{a}</div>; }\n"
                      "function Inner() { return <span />; }\n"
                      "export { Widget, Inner as Shelf };\n")
    by = {c.name: c for c in comps}
    assert set(by) == {"Widget", "Shelf"}
    assert by["Widget"].purpose == "The widget shelf."   # the file's comment, for its namesake
    assert by["Shelf"].purpose_source == "derived"


def test_anonymous_default_export_takes_the_file_name(tmp_path):
    (tmp_path / "user-card").mkdir()
    p = tmp_path / "user-card" / "index.tsx"
    p.write_text("export default function ({ name }: { name: string }) { return <b>{name}</b>; }\n")
    comps = scan_file(Project([tmp_path]), p, "user-card/index.tsx")
    assert comps[0].name == "UserCard" and comps[0].export == "default"


def test_import_counts_follow_barrels():
    by = {c.name: c for c in lib_of().components}
    assert by["Button"].imported_by == 4     # Page (via the barrel), Other, MessageItem, ChatBubble
    assert by["Avatar"].imported_by == 2
    assert by["MessageItem"].imported_by == 1
    assert by["ChatBubble"].imported_by == 0


def test_fast_on_a_few_hundred_files(tmp_path):
    import time
    src = (FIXTURE_APP / "src" / "components" / "Button.tsx").read_text()
    for i in range(300):
        (tmp_path / f"B{i}.tsx").write_text(src.replace("Button", f"Button{i}"))
    t = time.perf_counter()
    lib = scan([tmp_path], tmp_path)
    assert len(lib.components) == 300
    assert time.perf_counter() - t < 5


def test_plain_alias_export(tmp_path):
    comps = scan_text(tmp_path, "G.tsx",
                      "export function Grader({ n }: { n: number }) { return <b>{n}</b>; }\n"
                      "export const Preview = Grader;\n")
    by = {c.name: c for c in comps}
    assert set(by) == {"Grader", "Preview"}
    assert [p.name for p in by["Preview"].props] == ["n"] and by["Preview"].kind == "function"
