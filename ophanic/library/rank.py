"""Which components go in the prompt, when they don't all fit.

The hook has about 4k characters. Most-imported-first keeps the pieces that
are already shared and drops the generic building blocks nobody has picked up
yet (a ScrollListView imported once, a ListDetailView imported by none),
which are the ones a new view should be built from. So:

1. Building blocks always go in (up to half the room): names made only of
   layout words (SidePanel, ScrollListView, ListDetailView, Modal), or props
   shaped for any content (render props, generic `T` items).
2. The rest is ranked against the prompt: words shared with the component's
   name (most), purpose and props (less), weighted by how rare the word is in
   this library; a component named outright in the prompt goes first. The
   import count only breaks ties.
3. Fill to the cap, then print grouped by folder with short lines.

Deterministic: same library and prompt, same text.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict

from .model import Component

# words that make a name a layout piece when every word of it is one of these
GENERIC_WORDS = set("""
side scroll list detail details master split tabbed tab tabs panel pane view layout modal dialog card picker
sheet drawer menu popover tooltip dropdown toolbar bar sidebar header footer page shell frame container box
section grid stack row column table empty state spinner loader skeleton confirm overlay base generic simple
virtual infinite toggle button icon badge avatar chip tag input field form select search accordion carousel
collapsible window wrapper item items
""".split())
STOP = set("""
a an the and or of to in on at for with by from as is are be it its this that these those not no do does when
then than so if else into out up down over any all each every same one two new use used using can will should
must you your we our they their there here what which who how also just only like make makes made get set has
have had was were been being them it's don't per via etc props prop file files component components tsx ts js
jsx import export default const let return function type interface string number boolean void null undefined
true false react div span classname
call calls ticket repo typecheck npm run developer implement finish question questions reasonable work
works done pass passes test tests fake data end
""".split())  # the last two lines: dev talk in every prompt ("make reasonable calls", "Done when: tests pass")
NAME_W, PURPOSE_W, PROPS_W = 3.0, 1.0, 0.5
NAMED_BONUS = 12.0
FULL_TOP = 10  # this many prompt-related components get the long line, besides the building blocks


def _stem(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def tokens(text: str) -> list[str]:
    """Words of a prompt or a name: camelCase split, lowercased, stemmed, no stopwords."""
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", text)
    out = []
    for w in re.findall(r"[A-Za-z][a-z0-9]*|[A-Z]+", text):
        w = w.lower()
        if len(w) < 2 or w in STOP:
            continue
        out.append(_stem(w))
    return out


_FENCE = re.compile(r"```.*?(?:```|$)", re.S)
CODE_W = 0.25  # a word that only shows up in pasted code says less about what's wanted


def prompt_words(prompt: str) -> dict[str, float]:
    """Each word of the prompt with a weight: 1 if it's in the prose, CODE_W if
    it only appears inside fenced code (pasted files are context, not the ask)."""
    words = {w: CODE_W for block in _FENCE.findall(prompt) for w in tokens(block)}
    for w in tokens(_FENCE.sub(" ", prompt)):
        words[w] = 1.0
    return words


def _name_words(c: Component) -> list[str]:
    from .react import split_name
    return [w.lower() for w in split_name(c.name)]


def is_building_block(c: Component) -> bool:
    """A generic layout piece: a name made only of layout words, or props
    shaped for any content (render props, generic items)."""
    ws = _name_words(c)
    if ws and all(w in GENERIC_WORDS for w in ws):
        return True
    pt = c.props_type or ""
    if re.search(r"<\s*T\b", pt):
        return True
    for p in c.props:
        t = p.type or ""
        if re.match(r"render[A-Z]", p.name) and "ReactNode" in t:
            return True
        if re.search(r"\bT\[\]|Array<T>", t):
            return True
    return False


class Ranker:
    def __init__(self, components: list[Component]):
        self.components = components
        self.fields: dict[int, tuple[set[str], set[str], set[str]]] = {}
        df: dict[str, int] = defaultdict(int)
        for i, c in enumerate(components):
            name = {_stem(w) for w in _name_words(c)}
            purpose = set(tokens(c.purpose))
            props = set()
            for p in c.props:
                props.update(tokens(p.name))
            self.fields[i] = (name, purpose, props)
            for w in name | purpose | props:
                df[w] += 1
        n = max(len(components), 1)
        self.idf = {w: math.log(1 + n / d) for w, d in df.items()}

    def scores(self, prompt: str) -> list[float]:
        words = prompt_words(prompt)
        prose = re.sub(r"[^a-z0-9]", "", _FENCE.sub(" ", prompt).lower())
        code = re.sub(r"[^a-z0-9]", "", " ".join(_FENCE.findall(prompt)).lower())
        out = []
        for i, c in enumerate(self.components):
            name, purpose, props = self.fields[i]
            s = 0.0
            for w, ww in words.items():
                idf = self.idf.get(w)
                if idf is None:
                    continue
                if w in name:
                    s += NAME_W * idf * ww
                elif w in purpose:
                    s += PURPOSE_W * idf * ww
                elif w in props:
                    s += PROPS_W * idf * ww
            if len(c.name) > 3:
                if c.name.lower() in prose:
                    s += NAMED_BONUS  # named outright, or its words run together
                elif c.name.lower() in code:
                    s += NAMED_BONUS * CODE_W
            out.append(s)
        return out


RELATED_TOP = 20  # and among the prompt's best-ranked components


def related(components: list[Component], prompt: str) -> dict[int, float]:
    """The components a prompt is about: id -> score, for those whose name's
    leading word (its subject) is in the prompt's prose and isn't a layout word
    (Member in MemberList for "the members tab"; not Week in EventsWeekView for
    "joins this week", not View for "a detail view"), or that
    the prompt names outright, and that rank in the prompt's top RELATED_TOP.
    The heads-up speaks only about these."""
    if not prompt.strip():
        return {}
    prose_words = {w for w, ww in prompt_words(prompt).items() if ww >= 1.0}
    prose = re.sub(r"[^a-z0-9]", "", _FENCE.sub(" ", prompt).lower())
    ranker = Ranker(components)
    scores = ranker.scores(prompt)
    top = {i for i in sorted(range(len(components)), key=lambda i: -scores[i])[:RELATED_TOP] if scores[i] > 0}
    out: dict[int, float] = {}
    for i, c in enumerate(components):
        ws = _name_words(c)
        head = _stem(ws[0]) if ws else ""  # the subject: Events in EventsWeekView, not Week
        if i in top and ((head in prose_words and head not in GENERIC_WORDS)
                         or (len(c.name) > 3 and c.name.lower() in prose)):
            out[id(c)] = scores[i]
    return out


def rank(components: list[Component], prompt: str = "") -> list[tuple[Component, float, bool]]:
    """(component, score, building block) best first: score, then import count, then name."""
    scores = Ranker(components).scores(prompt) if prompt.strip() else [0.0] * len(components)
    rows = [(c, s, is_building_block(c)) for c, s in zip(components, scores)]
    rows.sort(key=lambda r: (-r[1], -(r[0].imported_by or 0), r[0].name.lower(), r[0].path))
    return rows


# ---- the lines -----------------------------------------------------------------

def _dir(path: str) -> str:
    return path.rsplit("/", 1)[0] + "/" if "/" in path else ""


def short_line(c: Component, full: bool = True) -> str:
    """◆Name[ (File.jsx)][ default] props: a, b?, +N more: purpose. The folder is
    its group's heading; the file is shown only when it isn't Name.tsx."""
    from .react import _shape, humanize, split_name
    fname = c.path.rsplit("/", 1)[-1]
    line = f"◆{c.name}"
    if fname != f"{c.name}.tsx":
        line += f" ({fname})"
    if c.export == "default":
        line += " default"
    required = sum(1 for p in c.props if not p.optional)
    props = c.props_required_first(limit=max(4, min(required, 6)) if full else 3)
    purpose_limit = 90 if full else 48
    if props:
        line += f" props: {props}"
    purpose = c.purpose or ""
    lead = humanize(c.name)
    if c.purpose_source == "derived" and _shape(split_name(c.name) or [c.name]) is None:
        # "Message list: MessageItem, AgentStatusLine; button" -> what it renders
        purpose = ("renders " + ", ".join(c.uses[:3]) + (" …" if len(c.uses) > 3 else "")) if c.uses else ""
    if purpose == lead:
        purpose = ""
    elif purpose.startswith(lead + ": "):
        purpose = purpose[len(lead) + 2:]
    if len(purpose) > purpose_limit:
        purpose = purpose[:purpose_limit - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return f"{line}: {purpose}" if purpose else line


def render(chosen: list[Component], full: set[int] | None = None) -> list[str]:
    """Grouped by folder, folders in the order their best component was chosen.
    Components in full (ids) get the long line, the rest a short one."""
    groups: dict[str, list[Component]] = {}
    for c in chosen:
        groups.setdefault(_dir(c.path), []).append(c)
    out = []
    for d, comps in groups.items():
        out.append(f"{d or './'}")
        out += [short_line(c, full is None or id(c) in full) for c in comps]
    return out


HEADER = "Grouped by folder; ◆X is in X.tsx in that folder unless another file is named."


def ranked_index(components: list[Component], prompt: str = "", cap: int = 4000,
                 more_where: str = "library.md") -> tuple[str, list[Component]]:
    """The index text for the prompt and the components in it."""
    rows = rank(components, prompt)
    budget = cap - len(HEADER) - 1 - 90  # room for the header and the "+N more" line
    # the long line for building blocks and the most related; short lines after
    full: set[int] = set()
    for c, score, block in rows:
        if block or (score > 0 and len(full) < FULL_TOP + sum(1 for r in rows if r[2])):
            full.add(id(c))
    chosen: list[Component] = []
    used = 0
    seen_dirs: set[str] = set()

    def take(c: Component) -> bool:
        nonlocal used
        d = _dir(c.path)
        k = len(short_line(c, id(c) in full)) + 1 + (0 if d in seen_dirs else len(d or "./") + 1)
        if used + k > budget:
            return False
        chosen.append(c)
        seen_dirs.add(d)
        used += k
        return True

    # 1. building blocks, best-ranked first, up to half the room
    for c, _, block in rows:
        if block and used < budget / 2:
            take(c)
    # 2. everything else in rank order, to the cap (what doesn't fit is skipped, smaller ones still go)
    have = {id(c) for c in chosen}
    for c, _, _ in rows:
        if id(c) not in have:
            take(c)
    order = {id(c): i for i, (c, _, _) in enumerate(rows)}
    chosen.sort(key=lambda c: order[id(c)])
    lines = [HEADER] + render(chosen, full)
    dropped = len(components) - len(chosen)
    if dropped:
        lines.append(f"(+{dropped} more components not shown, the least related to this prompt; "
                     f"all of them are in {more_where})")
    return "\n".join(lines), chosen
