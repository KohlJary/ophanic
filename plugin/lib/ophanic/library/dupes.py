"""Consolidation: components in the library that look like the same thing
built more than once.

Each pair is scored from four signals: the name (string similarity plus shared
words, weighted so common words like Panel count for less), the props
(Jaccard of prop names), the structure (Jaccard of the components and
elements it renders) and place (same directory, or the same naming family).
Pairs over the bar are grouped, groups are ranked by their strongest pair, and
each gets a suggested keeper: the most-imported member. Report only; nothing
is merged or rewritten.
"""
from __future__ import annotations

from .core import Library, Matcher, words
from .model import Component

BAR = 0.45          # a pair must score this to be reported
HEADS_UP_BAR = 0.55  # and this (and not be a family) for the hook to bring it up unasked
GENERIC_PROPS = {"children", "className", "style", "id", "onClose", "open", "title", "key", "ref"}


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _dir(c: Component) -> str:
    return c.path.rsplit("/", 1)[0] if "/" in c.path else ""


def pair_score(m: Matcher, a: Component, b: Component) -> tuple[float, list[str]]:
    pa = a.prop_names - GENERIC_PROPS
    pb = b.prop_names - GENERIC_PROPS
    if a.name != b.name and not (pa & pb) and not set(words(a.name)) & set(words(b.name)) \
            and not (set(a.uses) & set(b.uses)):
        return 0.0, []  # nothing in common past the name's letters: can't reach the bar
    name, shared = m.name_score(a.name, b.name)
    # one shared prop (`slug`) is thin evidence, so overlap counts in full only
    # from 2 shared props; 4+ shared props that mostly overlap is a shared interface
    common_props = pa & pb
    pj = _jaccard(pa, pb)
    props = pj * min(1.0, len(common_props) / 2)
    if len(common_props) >= 4 and pj >= 0.6:
        props = 1.0
    # structure: the components both render count fully; plain elements
    # (every form modal has button, form, input) count for half
    ca, cb = set(a.uses), set(b.uses)
    ea = {e for e in a.elements if e not in ("div", "span", "p")}
    eb = {e for e in b.elements if e not in ("div", "span", "p")}
    struct_c = _jaccard(ca, cb) * min(1.0, len(ca & cb) / 2)
    struct_e = _jaccard(ea, eb) * min(1.0, len(ea & eb) / 3)
    struct = max(struct_c, 0.5 * struct_e)
    sa, sb = ca | ea, cb | eb
    same_dir = _dir(a) == _dir(b)
    wa, wb = words(a.name), words(b.name)
    family = bool(wa and wb and wa[-1] == wb[-1])
    place = 1.0 if same_dir else 0.0
    if family:
        place = max(place, 0.5)
    if a.name == b.name:
        name = 1.0
    score = 0.3 * name + 0.35 * props + 0.25 * struct + 0.1 * place
    # duplicates share an interface: lookalikes that take different props are
    # siblings (CreateChannelModal, CreateServerModal), not copies
    if a.name != b.name and props < 0.3:
        score *= 0.7 if struct_c >= 0.5 else 0.55
    why = []
    if a.name == b.name:
        why.append("same name")
    elif shared:
        why.append("names share " + ", ".join(shared))
    elif name >= 0.6:
        why.append("similar names")
    if props >= 0.3:
        common = sorted(pa & pb)
        why.append(f"same props ({', '.join(common[:5])})" if props >= 0.99 else f"props overlap ({', '.join(common[:5])})")
    if struct >= 0.25:
        common = sorted(sa & sb)
        why.append(f"render the same things ({', '.join(common[:4])})")
    if same_dir:
        why.append("same directory")
    return score, why


def _overlap(a: set, b: set) -> float:
    """Of the smaller set, the share in the other: a new component built thin
    is contained in the established one, which has grown more props."""
    return len(a & b) / min(len(a), len(b)) if a and b else 0.0


# every controlled input and form takes these: sharing them says less
INPUT_PROPS = {"value", "onChange", "disabled", "label", "placeholder", "onSubmit", "onCancel", "onConfirm", "onSave",
               "name", "type"}
CATCH_BAR = 0.35  # the post-write catch (see catch_score); set on fresh pairs, not on bet #316's dupes


def catch_score(m: Matcher, new: Component, old: Component) -> tuple[float, list[str]]:
    """How much a component just written looks like one the library has.

    Not pair_score: that one is symmetric and tuned for a codebase's settled
    pairs. Here one side was written a minute ago, usually thinner than the one
    it copies, under another name. So props count by how many of the new one's
    props the old one has (value/onChange-style input props at half), structure
    by containment (the share of the smaller side found in the larger), each
    scaled by how much is shared (one prop or a lone <button> is thin), and the
    name counts for about a third. Shared plain elements count for half of
    shared components."""
    pa = new.prop_names - GENERIC_PROPS
    pb = old.prop_names - GENERIC_PROPS
    name, shared = m.name_score(new.name, old.name)
    if new.name == old.name:
        name = 1.0
    common_props = pa & pb
    # the share of the new one's props the old one has (not the other way: a
    # one-prop old component is "contained" in anything that takes that prop)
    def wt(ps):
        return sum(0.5 if p in INPUT_PROPS else 1.0 for p in ps)
    shared_w = wt(common_props)
    props = (shared_w / wt(pa) if pa else 0.0) * min(1.0, shared_w / 2)
    ca, cb = set(new.uses), set(old.uses)
    plain = ("div", "span", "p")
    ea = {e for e in new.elements if e not in plain}
    eb = {e for e in old.elements if e not in plain}
    struct_c = _overlap(ca, cb) * min(1.0, len(ca & cb) / 2)
    struct_e = _overlap(ea, eb) * min(1.0, len(ea & eb) / 3)
    struct = max(struct_c, 0.5 * struct_e)
    score = 0.35 * name + 0.4 * props + 0.25 * struct
    # name alone, or plain elements alone, isn't a copy: a copy shares an interface
    if props < 0.3 and name < 0.6:
        score *= 0.6
    why = []
    if new.name == old.name:
        why.append("same name")
    elif shared:
        why.append("names share " + ", ".join(shared))
    elif name >= 0.6:
        why.append("similar names")
    if props >= 0.3:
        why.append(f"props overlap ({', '.join(sorted(common_props)[:5])})")
    if struct >= 0.25:
        why.append(f"render the same things ({', '.join(sorted((ca | ea) & (cb | eb))[:4])})")
    return score, why


def _family(members: list[Component], core: tuple[Component, Component]) -> str | None:
    """Why a group is a family (one per plugin, kind or route, built to one
    contract) rather than one thing built twice, or None."""
    shared = set(members[0].contracts)
    for c in members[1:]:
        shared &= set(c.contracts)
    if shared:
        return f"registered in the same slot ({', '.join(sorted(shared))})"
    suffixes = {(words(c.name) or [""])[-1] for c in members}
    dirs = [_dir(c) for c in members]
    a, b = core
    pa, pb = a.prop_names - GENERIC_PROPS, b.prop_names - GENERIC_PROPS
    if len(suffixes) == 1 and len(set(dirs)) == len(dirs) and _jaccard(pa, pb) >= 0.5:
        return f"one {next(iter(suffixes))} per directory, with the same props"
    return None


def find_dupes(lib: Library, bar: float = BAR, limit: int | None = None) -> list[dict]:
    """Groups of lookalike components, strongest first. Each group is kind
    "duplicate" (probably one thing built twice) or "family" (same contract)."""
    comps = lib.components
    m = Matcher(comps)
    scores: dict[tuple[int, int], tuple[float, list[str]]] = {}
    for i in range(len(comps)):
        for j in range(i + 1, len(comps)):
            a, b = comps[i], comps[j]
            if a.path == b.path and a.name != b.name:
                # parts of one file (Foo and FooItem) are a design, not a copy
                continue
            s, why = pair_score(m, a, b)
            if s >= bar:
                scores[(i, j)] = (s, why)
    pairs = sorted(((s, i, j, why) for (i, j), (s, why) in scores.items()), key=lambda p: (-p[0], p[1], p[2]))

    def clears(x: int, y: int) -> bool:
        return (min(x, y), max(x, y)) in scores

    # Grow groups from their strongest pair (the core). A newcomer joins only if
    # it clears the bar against both core members, so a group can't chain
    # A~B~C into one when A and C have little to do with each other.
    groups: list[dict] = []
    member_of: dict[int, int] = {}
    for s, i, j, why in pairs:
        gi, gj = member_of.get(i), member_of.get(j)
        if gi is None and gj is None:
            member_of[i] = member_of[j] = len(groups)
            groups.append({"core": (i, j), "members": [i, j], "best": (s, why)})
            continue
        if gi is not None and gj is not None:
            continue
        g, new = (gi, j) if gi is not None else (gj, i)
        ci, cj = groups[g]["core"]
        if clears(new, ci) and clears(new, cj):
            groups[g]["members"].append(new)
            member_of[new] = g
    out = []
    for grp in groups:
        conf, why = grp["best"]
        mem = sorted((comps[k] for k in grp["members"]), key=lambda c: (-(c.imported_by or 0), c.path, c.name))
        keeper = mem[0]
        family = _family(mem, (comps[grp["core"][0]], comps[grp["core"][1]]))
        out.append({
            "kind": "family" if family else "duplicate",
            "confidence": round(conf, 2),
            "why": "; ".join(why) or "similar",
            "contract": family,
            "keeper": {"name": keeper.name, "path": keeper.path, "imported_by": keeper.imported_by or 0,
                       "export": keeper.export, "props": keeper.props_required_first(limit=8, types=True)},
            "members": [
                {"name": c.name, "path": c.path, "props": c.props_text(limit=8), "imported_by": c.imported_by or 0}
                for c in mem
            ],
        })
    # a family is the slot, however the core-based grouping split it up
    merged: dict[str, dict] = {}
    rest = []
    for g in out:
        key = g["contract"] if g["kind"] == "family" and g["contract"].startswith("registered") else None
        if key is None:
            rest.append(g)
        elif key in merged:
            have = {(m["name"], m["path"]) for m in merged[key]["members"]}
            merged[key]["members"] += [m for m in g["members"] if (m["name"], m["path"]) not in have]
            merged[key]["confidence"] = max(merged[key]["confidence"], g["confidence"])
        else:
            merged[key] = g
    out = rest + list(merged.values())
    out.sort(key=lambda g: (g["kind"] != "duplicate", -g["confidence"], g["keeper"]["name"], g["keeper"]["path"]))
    return out[:limit] if limit else out


def duplicates(groups: list[dict]) -> list[dict]:
    return [g for g in groups if g.get("kind", "duplicate") == "duplicate"]


def families(groups: list[dict]) -> list[dict]:
    return [g for g in groups if g.get("kind") == "family"]


def group_key(g: dict) -> str:
    return "|".join(sorted(f"{m['name']}@{m['path']}" for m in g["members"]))


def _member_lines(g: dict, keeper_note: bool) -> list[str]:
    out = []
    for m in g["members"]:
        keep = ""
        if keeper_note and (m["name"], m["path"]) == (g["keeper"]["name"], g["keeper"]["path"]):
            exp = g["keeper"].get("export")
            keep = "  <- keep (most imported" + (f", {exp} export" if exp else "") + ")"
        props = f" props: {m['props']}" if m["props"] else ""
        out.append(f"   ◆{m['name']} ({m['path']}){props} · imported by {m['imported_by']}{keep}")
    return out


FAMILY_NOTE = "These share a contract; a shared shell might be worth extracting."


def render_text(groups: list[dict]) -> str:
    dup, fam = duplicates(groups), families(groups)
    out: list[str] = []
    if dup:
        out += [f"{len(dup)} group(s) of components that look built more than once (strongest first):", ""]
        for n, g in enumerate(dup, 1):
            out.append(f"{n}. {g['confidence']:.2f}  " + " / ".join(f"◆{m['name']}" for m in g["members"]))
            out.append(f"   why: {g['why']}")
            out += _member_lines(g, True)
            out.append("")
    else:
        out += ["No components look built more than once.", ""]
    if fam:
        out += [f"{len(fam)} famil{'y' if len(fam) == 1 else 'ies'} (same contract, built that way on purpose). "
                f"{FAMILY_NOTE}", ""]
        for n, g in enumerate(fam, 1):
            out.append(f"{n}. " + " / ".join(f"◆{m['name']}" for m in g["members"]))
            out.append(f"   {g['contract']}; {g['why']}")
            out += _member_lines(g, False)
            out.append("")
    return "\n".join(out)


def render_markdown(groups: list[dict]) -> str:
    dup, fam = duplicates(groups), families(groups)
    out = ["# Components that look built more than once", "",
           "Generated by `ophanic dupes`. A report, not a verdict: each group is worth a look, "
           "and the keeper is the most-imported member.", ""]
    if not dup:
        out += ["None found.", ""]
    for n, g in enumerate(dup, 1):
        out.append(f"## {n}. " + " / ".join(f"◆{m['name']}" for m in g["members"]) + f" ({g['confidence']:.2f})")
        out += ["", f"Why: {g['why']}. Keeper: ◆{g['keeper']['name']} ({g['keeper']['path']}"
                f"{', ' + g['keeper']['export'] + ' export' if g['keeper'].get('export') else ''}).", ""]
        for m in g["members"]:
            props = f", props: {m['props']}" if m["props"] else ""
            out.append(f"- ◆{m['name']} `{m['path']}`{props}, imported by {m['imported_by']}")
        out.append("")
    if fam:
        out += ["# Families (same contract)", "", FAMILY_NOTE, ""]
        for g in fam:
            out.append("## " + " / ".join(f"◆{m['name']}" for m in g["members"]))
            out += ["", f"{g['contract'][:1].upper()}{g['contract'][1:]}; {g['why']}.", ""]
            for m in g["members"]:
                props = f", props: {m['props']}" if m["props"] else ""
                out.append(f"- ◆{m['name']} `{m['path']}`{props}")
            out.append("")
    return "\n".join(out).rstrip() + "\n"
