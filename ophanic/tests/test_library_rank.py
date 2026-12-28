"""What the prompt gets when the library doesn't fit: ranked by the prompt,
building blocks always in; props in the warnings; descriptions by priority."""
from pathlib import Path

from ophanic.library.model import Component, Prop
from ophanic.library.rank import HEADER, is_building_block, rank, ranked_index, short_line
from ophanic.library.react import Project, derive_purpose, scan_file


def comp(name, path=None, imported=0, props=(), purpose="", export="named", props_type=None, source="comment"):
    return Component(name=name, path=path or f"src/components/{name}.tsx", export=export,
                     props=[Prop(p.rstrip("?"), p.endswith("?"), t) for p, t in props],
                     props_type=props_type, purpose=purpose, purpose_source=source, imported_by=imported)


def domain_library(n=60):
    """Lots of well-imported domain components with long lines, and a few that matter."""
    comps = [comp(f"Billing{i}Widget", imported=50 - i % 50,
                  props=[(f"account{i}", "string"), ("invoice", "Invoice"), ("currency?", "string"),
                         ("onPay", "() => void"), ("onRefund?", "() => void")],
                  purpose="Shows the account's billing figures for the finance dashboard, per month.")
             for i in range(n)]
    comps.append(comp("SidePanel", imported=0, props=[("title", "string"), ("onClose", "() => void"),
                                                      ("children", "ReactNode")], source="derived",
                      purpose=derive_purpose("SidePanel", [], [], [Prop("title"), Prop("onClose"),
                                                                   Prop("children")])))
    comps.append(comp("ReactionSummary", imported=0, props=[("reactions", "Reaction[]")],
                      purpose="Who reacted to a message with which emoji."))
    comps.append(comp("EmojiPicker", imported=1, props=[("onSelect", "(emoji: string) => void")],
                      purpose="The quick emoji chooser."))
    return comps


# ---- ranking --------------------------------------------------------------------

def test_rank_follows_the_prompt_not_the_import_count():
    lib = domain_library()
    rows = rank(lib, "Add a reactions panel: list who reacted to a message, with an emoji picker")
    top = [c.name for c, _, _ in rows[:3]]
    assert set(top) >= {"ReactionSummary", "EmojiPicker"}


def test_a_component_named_in_the_prompt_goes_first():
    lib = domain_library()
    rows = rank(lib, "use Billing17Widget for this")
    assert rows[0][0].name == "Billing17Widget"


def test_no_prompt_falls_back_to_import_count():
    lib = domain_library()
    rows = rank(lib, "")
    assert rows[0][0].imported_by == max(c.imported_by for c in lib)


def test_capped_index_keeps_relevant_and_drops_the_popular_rest():
    lib = domain_library()
    text, chosen = ranked_index(lib, "a reactions panel with the emoji picker", cap=1500)
    names = {c.name for c in chosen}
    assert {"ReactionSummary", "EmojiPicker", "SidePanel"} <= names
    assert len(text) <= 1500 + 100
    assert text.splitlines()[0] == HEADER
    assert text.splitlines()[-1].startswith(f"(+{len(lib) - len(chosen)} more components not shown")


# ---- building blocks -----------------------------------------------------------

def test_building_blocks_by_name_or_props_shape():
    assert is_building_block(comp("SidePanel"))
    assert is_building_block(comp("ScrollListView"))
    assert is_building_block(comp("ListDetailView"))
    assert is_building_block(comp("Modal"))
    assert not is_building_block(comp("EventsPanel"))           # a domain word in the name
    assert not is_building_block(comp("MessageItem"))
    # props shaped for any content: render props, generic items
    assert is_building_block(comp("Shelf", props=[("renderItem", "(item: T) => ReactNode")]))
    assert is_building_block(comp("Rack", props=[("items", "T[]")]))
    assert is_building_block(comp("Thing", props_type="ThingProps<T>"))


def test_building_block_is_in_even_when_the_prompt_never_mentions_it():
    lib = domain_library()
    _, chosen = ranked_index(lib, "fix the invoice refund flow", cap=1200)
    assert "SidePanel" in {c.name for c in chosen}            # imported by none, still offered


# ---- lines ----------------------------------------------------------------------

def test_short_line_is_short_and_says_what_it_needs():
    c = comp("KindBadge", path="src/components/KindBadge.tsx", props=[("kind?", "string"), ("title?", "string")],
             purpose="The one word for what a member is.")
    assert short_line(c) == "◆KindBadge props: kind?, title?: The one word for what a member is."
    c = comp("AuthorKindBadge", path="src/components/KindBadge.tsx", export="default",
             props=[("compact?", "boolean"), ("author", "Actor"), ("message", "Message")])
    assert short_line(c).startswith("◆AuthorKindBadge (KindBadge.tsx) default props: author, message, compact?")
    many = comp("Big", props=[(f"p{i}", "string") for i in range(9)])
    assert "+3 more" in short_line(many) and "+6 more" in short_line(many, full=False)


def test_index_is_grouped_by_folder():
    lib = [comp("A", path="src/a/A.tsx", imported=3), comp("B", path="src/b/B.tsx", imported=2),
           comp("C", path="src/a/C.tsx", imported=1)]
    text, _ = ranked_index(lib, "")
    assert text.splitlines()[1:] == ["src/a/", "◆A", "◆C", "src/b/", "◆B"]


# ---- props in warnings ----------------------------------------------------------

def test_usage_note_names_the_export_style_and_required_props_first():
    c = comp("EventEmbed", props=[("serverSlug?", "string"), ("slug", "string"),
                                  ("onNavigate?", "(embed: EventEmbedView) => void")])
    note = c.usage_note()
    assert note.startswith("`import { EventEmbed }` from src/components/EventEmbed.tsx (a named export, not default)")
    assert note.endswith("props: slug: string, serverSlug?: string, onNavigate?: (embed: EventEmbedView) => void")
    d = comp("FileEmbed", export="default", props=[("slug", "string")])
    assert d.usage_note().startswith("`import FileEmbed` from src/components/FileEmbed.tsx (a default export, not named)")


def test_heads_up_names_the_keepers_props_and_export(app):
    from ophanic.library import auto
    ctx = auto.prompt_context(app, "props-session")
    first = ctx.splitlines()[0]
    assert "Reuse the keeper (◆MessageItem, imported 1×): `import { MessageItem }`" in first
    assert "(a named export, not default); props: message: Message, onReply?: () => void" in first


# ---- descriptions ---------------------------------------------------------------

def scan_text(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text)
    return {c.name: c for c in scan_file(Project([tmp_path]), p, name)}


def test_description_priority(tmp_path):
    # 1. the component's own comment beats the props doc
    both = scan_text(tmp_path, "Both.tsx", """
/** Props doc. */
export interface BothProps { a: string }

/** The component's own words. */
export function Both({ a }: BothProps) { return <div>{a}</div>; }
""")["Both"]
    assert (both.purpose, both.purpose_source) == ("The component's own words.", "comment")
    # 2. then the props interface's doc comment
    pd = scan_text(tmp_path, "ListDetailView.tsx", """
/**
 * Generic list-detail layout: searchable left rail + main detail area.
 * More detail here.
 */
export interface ListDetailViewProps<T> { items: T[]; renderDetail: (item: T | null) => ReactNode }

export function ListDetailView<T>({ items, renderDetail }: ListDetailViewProps<T>) {
  return <div>{renderDetail(null)}</div>;
}
""")["ListDetailView"]
    assert pd.purpose_source == "props-doc"
    assert pd.purpose == "Generic list-detail layout: searchable left rail + main detail area."
    # 3. then derived, saying what a generic name is for
    der = scan_text(tmp_path, "MasterDetailView.tsx", """
export function ListDetailView({ title, onClose, searchPlaceholder }: { title?: string; onClose?: () => void; searchPlaceholder?: string }) {
  return <div><input /><button onClick={onClose}>x</button></div>;
}
""")["ListDetailView"]
    assert der.purpose_source == "derived"
    assert der.purpose == ("List detail view: a list on the left, the selected item's detail on the right; "
                           "has title, close button, search box")


def test_derived_purpose_shapes():
    assert derive_purpose("ScrollListView", [], [], [Prop("onLoadMore"), Prop("emptyMessage")]) == \
        "Scroll list view: a scrolling list of items; has empty state, load more"
    assert derive_purpose("EmojiPicker", [], ["button"]) == "Emoji picker: pick an emoji from a list"
    assert derive_purpose("TabbedView", [], []) == "Tabbed view: a tab bar and the selected tab's content"
    # a domain panel doesn't get "a panel for events": the old derivation stays
    assert derive_purpose("EventsPanel", ["EventsMonthView"], ["button"]) == "Events panel: EventsMonthView; button"
    # deterministic
    assert derive_purpose("SidePanel", [], [], [Prop("title")]) == derive_purpose("SidePanel", [], [], [Prop("title")])


def test_pasted_code_counts_less_than_the_ask():
    from ophanic.library.rank import CODE_W, prompt_words
    w = prompt_words("Build an upcoming events panel.\n\n```tsx\nimport { MemberList } from './MemberList';\n```\n")
    assert w["event"] == 1.0 and w["member"] == CODE_W
    lib = [comp("MemberList", imported=9, purpose="Members of a server."),
           comp("EventCard", imported=0, purpose="An event's card.")]
    rows = rank(lib, "Show the card for an event here.\n```tsx\n<MemberList members={m} /> <MemberList />\n```")
    assert rows[0][0].name == "EventCard"
