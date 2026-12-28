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

BAR = 0.55          # a pair must score this to count
HEADS_UP_BAR = 0.6  # and this for the hook to bring it up unasked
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
    # one shared prop (`slug`) or one shared element (`button`) is thin
    # evidence, so overlap counts in full only from 2 props / 3 parts up
    props = _jaccard(pa, pb) * min(1.0, len(pa & pb) / 2)
    sa = set(a.uses) | {e for e in a.elements if e not in ("div", "span")}
    sb = set(b.uses) | {e for e in b.elements if e not in ("div", "span")}
    struct = _jaccard(sa, sb) * min(1.0, len(sa & sb) / 3)
    same_dir = _dir(a) == _dir(b)
    wa, wb = words(a.name), words(b.name)
    family = bool(wa and wb and wa[-1] == wb[-1])
    place = 1.0 if same_dir else 0.0
    if family:
        place = max(place, 0.5)
    if a.name == b.name:
        name = 1.0
    score = 0.3 * name + 0.35 * props + 0.25 * struct + 0.1 * place
    # evidence beyond the name: siblings named alike (XPanel, YPanel) that take
    # different props and render different things are a family, not duplicates
    if a.name != b.name and props < 0.3 and struct < 0.3:
        score *= 0.6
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
    if struct >= 0.3:
        common = sorted(sa & sb)
        why.append(f"render the same things ({', '.join(common[:4])})")
    if same_dir:
        why.append("same directory")
    return score, why


def find_dupes(lib: Library, bar: float = BAR, limit: int | None = None) -> list[dict]:
    comps = lib.components
    m = Matcher(comps)
    pairs = []
    for i in range(len(comps)):
        for j in range(i + 1, len(comps)):
            a, b = comps[i], comps[j]
            if a.path == b.path and a.name != b.name:
                # parts of one file (Foo and FooItem) are a design, not a copy
                continue
            s, why = pair_score(m, a, b)
            if s >= bar:
                pairs.append((s, i, j, why))
    pairs.sort(key=lambda p: (-p[0], p[1], p[2]))
    parent = list(range(len(comps)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    best: dict[int, tuple[float, list[str]]] = {}
    for s, i, j, why in pairs:
        ri, rj = find(i), find(j)
        if ri != rj:
            # keep groups tight: join only if this pair is strong for both sides
            parent[rj] = ri
            prev = best.pop(rj, None)
            cur = best.get(ri)
            cands = [x for x in (cur, prev, (s, why)) if x]
            best[ri] = max(cands, key=lambda x: x[0])
    groups: dict[int, list[int]] = {}
    for s, i, j, _ in pairs:
        r = find(i)
        g = groups.setdefault(r, [])
        for k in (i, j):
            if k not in g:
                g.append(k)
    out = []
    for r, members in groups.items():
        conf, why = best[r]
        mem = sorted((comps[k] for k in members), key=lambda c: (-(c.imported_by or 0), c.path, c.name))
        keeper = mem[0]
        out.append({
            "confidence": round(conf, 2),
            "why": "; ".join(why) or "similar",
            "keeper": {"name": keeper.name, "path": keeper.path, "imported_by": keeper.imported_by or 0},
            "members": [
                {"name": c.name, "path": c.path, "props": c.props_text(limit=8), "imported_by": c.imported_by or 0}
                for c in mem
            ],
        })
    out.sort(key=lambda g: (-g["confidence"], g["keeper"]["name"], g["keeper"]["path"]))
    return out[:limit] if limit else out


def group_key(g: dict) -> str:
    return "|".join(sorted(f"{m['name']}@{m['path']}" for m in g["members"]))


def render_text(groups: list[dict]) -> str:
    if not groups:
        return "No components look built more than once.\n"
    out = [f"{len(groups)} group(s) of components that look built more than once (strongest first):", ""]
    for n, g in enumerate(groups, 1):
        names = " / ".join(f"◆{m['name']}" for m in g["members"])
        out.append(f"{n}. {g['confidence']:.2f}  {names}")
        out.append(f"   why: {g['why']}")
        for m in g["members"]:
            keep = "  <- keep (most imported)" if (m["name"], m["path"]) == (g["keeper"]["name"], g["keeper"]["path"]) else ""
            props = f" props: {m['props']}" if m["props"] else ""
            out.append(f"   ◆{m['name']} ({m['path']}){props} · imported by {m['imported_by']}{keep}")
        out.append("")
    return "\n".join(out)


def render_markdown(groups: list[dict]) -> str:
    head = ["# Components that look built more than once", "",
            "Generated by `ophanic dupes`. A report, not a verdict: each group is worth a look, "
            "and the keeper is the most-imported member.", ""]
    if not groups:
        return "\n".join(head + ["None found."]) + "\n"
    body = []
    for n, g in enumerate(groups, 1):
        body.append(f"## {n}. " + " / ".join(f"◆{m['name']}" for m in g["members"]) + f" ({g['confidence']:.2f})")
        body.append("")
        body.append(f"Why: {g['why']}. Keeper: ◆{g['keeper']['name']} ({g['keeper']['path']}).")
        body.append("")
        for m in g["members"]:
            props = f", props: {m['props']}" if m["props"] else ""
            body.append(f"- ◆{m['name']} `{m['path']}`{props}, imported by {m['imported_by']}")
        body.append("")
    return "\n".join(head + body).rstrip() + "\n"
