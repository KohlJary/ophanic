"""Families vs duplicates: components built to one contract on purpose (one
per plugin, kind or route) are not the same thing built twice."""
from pathlib import Path

from ophanic.library import auto, scan
from ophanic.library.contracts import slot_name
from ophanic.library.core import Library
from ophanic.library.dupes import HEADS_UP_BAR, duplicates, families, find_dupes, render_text
from ophanic.library.model import Component, Prop

INLINE = """export function {Name}Inline({{ slug, routeBase, onClick }}: {{ slug: string; routeBase: string; onClick?: () => void }}) {{
  return <button onClick={{onClick}}><b>{{slug}}</b><i>{{routeBase}}</i></button>;
}}
"""
ENTRY = """import {{ createElement }} from 'react';
import {{ {Name}Inline }} from './client';
export function setup(api) {{
  const InlineBound = (props) =>
    createElement({Name}Inline, {{ ...props, routeBase: '/x' }});
  api.registerEmbed({{
    kind: '{name}',
    renderInline: InlineBound,
  }});
}}
"""
BUILTIN = """import {{ createElement }} from 'react';
import {{ EventInline }} from './EventInline';
registerEmbed({{ kind: 'event', Inline: EventInline }});
"""


def write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def plugin_tree(root: Path) -> None:
    for name in ("polls", "tasks", "boards"):
        Name = name.capitalize()
        write(root, f"plugins/{name}/client.tsx", INLINE.format(Name=Name))
        write(root, f"plugins/{name}/client-entry.ts", ENTRY.format(Name=Name, name=name))


def test_slot_names_normalize_by_register_call():
    assert slot_name("registerEmbed", "renderInline") == "embed:inline"
    assert slot_name("registerEmbed", "Inline") == "embed:inline"
    assert slot_name("registerView", "render") == "view"
    assert slot_name("registerView", "View") == "view"
    assert slot_name(None, "component") == "component"


def test_registered_components_get_their_slot_through_wrappers(tmp_path):
    plugin_tree(tmp_path)
    write(tmp_path, "client/EventInline.tsx", INLINE.format(Name="Event"))
    write(tmp_path, "client/register.ts", BUILTIN)
    lib = scan([tmp_path], tmp_path)
    assert {c.name: c.contracts for c in lib.components} == {
        "BoardsInline": ["embed:inline"], "EventInline": ["embed:inline"],
        "PollsInline": ["embed:inline"], "TasksInline": ["embed:inline"],
    }


def test_registered_family_is_not_a_duplicate_and_never_heads_up(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    (tmp_path / ".git").mkdir()
    plugin_tree(tmp_path)
    groups = find_dupes(scan([tmp_path], tmp_path))
    assert duplicates(groups) == []
    fam = families(groups)
    assert len(fam) == 1 and fam[0]["contract"] == "registered in the same slot (embed:inline)"
    assert {m["name"] for m in fam[0]["members"]} == {"PollsInline", "TasksInline", "BoardsInline"}
    text = render_text(groups)
    assert "No components look built more than once." in text
    assert "These share a contract; a shared shell might be worth extracting." in text
    assert "Heads up" not in auto.prompt_context(tmp_path, "s")


def test_structural_family_without_a_registry(tmp_path):
    for name in ("music", "record", "room"):
        write(tmp_path, f"plugins/{name}/client.tsx",
              f"export function {name.capitalize()}View({{ routeBase, who, onClose }}: "
              "{ routeBase: string; who?: string; onClose: () => void }) {\n"
              "  return <section><h2>{who}</h2><button onClick={onClose}>x</button><p>{routeBase}</p></section>;\n}\n")
    groups = find_dupes(scan([tmp_path], tmp_path))
    assert duplicates(groups) == []
    assert families(groups)[0]["contract"] == "one view per directory, with the same props"


def comp(name, path, props=(), uses=(), elements=()):
    return Component(name=name, path=path, props=[Prop(p) for p in props], uses=list(uses), elements=list(elements))


def test_groups_do_not_chain(tmp_path):
    # A and B share props; B and C share other props; A and C share almost nothing
    a = comp("AlphaCard", "src/a/AlphaCard.tsx", ["user", "avatar", "status"], ["Avatar", "Badge"])
    b = comp("AlphaTile", "src/a/AlphaTile.tsx", ["user", "avatar", "status", "price", "cart"], ["Avatar", "Badge", "Price", "Cart"])
    c = comp("CartTile", "src/a/CartTile.tsx", ["price", "cart", "qty"], ["Price", "Cart"])
    lib = Library(root=tmp_path, components=[a, b, c])
    groups = find_dupes(lib, bar=0.3)   # A~B 0.57 and B~C 0.46 clear it; A~C is 0
    assert [sorted(m["name"] for m in g["members"]) for g in groups] == [["AlphaCard", "AlphaTile"]]
    for g in groups:
        names = {m["name"] for m in g["members"]}
        assert not {"AlphaCard", "CartTile"} <= names, f"chained: {names}"


def test_bar_fires_on_a_rebuilt_component_not_on_html_siblings(app):
    groups = find_dupes(scan([app / "src"], app))
    dup = duplicates(groups)
    assert [sorted(m["name"] for m in g["members"]) for g in dup] == [["ChatBubble", "MessageItem"]]
    assert dup[0]["confidence"] >= HEADS_UP_BAR
    # two form modals that share only plain elements and onClose: siblings
    root = app / "src" / "components"
    (root / "CreateChannelModal.tsx").write_text(
        "export function CreateChannelModal({ onCreateChannel, onClose }: { onCreateChannel: (n: string) => void; onClose: () => void }) "
        "{ return <form><h2>New channel</h2><input /><button>Create</button><button onClick={onClose}>x</button></form>; }\n")
    (root / "CreateServerModal.tsx").write_text(
        "export function CreateServerModal({ onCreateServer, onJoinServer, onClose }: { onCreateServer: () => void; onJoinServer: () => void; onClose: () => void }) "
        "{ return <form><h2>New server</h2><input /><button>Create</button><button onClick={onClose}>x</button></form>; }\n")
    groups = find_dupes(scan([app / "src"], app))
    for g in groups:
        names = {m["name"] for m in g["members"]}
        if names == {"CreateChannelModal", "CreateServerModal"}:
            assert g["confidence"] < HEADS_UP_BAR


def test_post_write_stays_quiet_for_a_new_family_member(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    (tmp_path / ".git").mkdir()
    plugin_tree(tmp_path)
    auto.ensure(tmp_path)
    write(tmp_path, "plugins/decks/client.tsx", INLINE.format(Name="Decks"))
    assert auto.post_write_context(tmp_path / "plugins" / "decks" / "client.tsx") == ""
