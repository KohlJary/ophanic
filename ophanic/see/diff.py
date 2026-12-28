"""Drawing vs build: the differences, in plain words a model can act on.

For each breakpoint block in the drawing, pick the capture it describes (a width name
like @desktop or @narrow, a number like @390, or a state name given with --state), match
◆names to the build's components, and list: missing, hidden, extra, visible-but-not-drawn,
wrong containment, wrong order, and widths off by more than a tolerance.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .drawing import DrawnComp, DrawnLayout, match_name
from .grid import Capture, notices, relation

WIDE = {"desktop", "wide", "default", "layout", "laptop", "large", "lg", "xl", "full"}
MID = {"tablet", "medium", "md", "ipad"}
NARROW = {"narrow", "mobile", "phone", "small", "sm", "xs", "handset"}
TABLET_PX = 768
FLIP = {"left of": "right of", "right of": "left of", "above": "below", "below": "above"}


@dataclass
class BlockDiff:
    block: str
    state: str | None = None
    width: int | None = None
    items: list[dict] = field(default_factory=list)  # {kind, text}
    skipped: str = ""

    def add(self, kind: str, text: str) -> None:
        self.items.append(dict(kind=kind, text=text))


def _num(name: str) -> int | None:
    m = re.fullmatch(r"(\d{3,4})(px)?", name)
    return int(m.group(1)) if m else None


def block_target(name: str, states: list[str], widths: list[int], only_block: bool) -> tuple[str, int] | str:
    """(state, width) a drawing block describes, or a reason it can't be compared."""
    tag = name.strip().split()[0].lower() if name.strip() else ""
    widths = sorted(widths)
    if tag in [s.lower() for s in states]:
        return next(s for s in states if s.lower() == tag), widths[-1]
    n = _num(tag)
    if n is not None:
        return ("initial", n) if n in widths else f"@{name}: not rendered at {n}px"
    if tag in WIDE:
        return ("initial", widths[-1]) if widths[-1] >= 900 else f"@{name}: no desktop width (900px or more) rendered"
    if tag in NARROW:
        return ("initial", widths[0]) if widths[0] <= 600 else f"@{name}: no phone width (600px or less) rendered"
    if tag in MID:
        mid = min(widths, key=lambda w: abs(w - TABLET_PX))
        return ("initial", mid) if 600 <= mid <= 1024 else f"@{name}: no tablet-sized width rendered"
    if only_block:
        return "initial", widths[-1]
    return f"@{name}: not a width or a --state name; pass --state {tag}=<js> to show it"


def widths_for(layouts: list[DrawnLayout], widths: list[int]) -> list[int]:
    """Extra widths a drawing asks for: @390 renders at 390, @tablet at 768."""
    out = set(widths)
    for lay in layouts:
        tag = lay.name.strip().split()[0].lower() if lay.name.strip() else ""
        n = _num(tag)
        if n:
            out.add(n)
        if tag in MID and not any(600 <= w <= 1024 for w in out):
            out.add(TABLET_PX)
    return sorted(out)


def _built_inside(cap: Capture, inner: str, outer: str) -> bool:
    a, b = cap.components[inner], cap.components[outer]
    if outer in a.ancestors:
        return True
    return bool(a.box and b.box and b.box.contains(a.box))


def compare(lay: DrawnLayout, cap: Capture, all_layouts: list[DrawnLayout], tol: float = 0.10) -> BlockDiff:
    d = BlockDiff(block=lay.name, state=cap.state, width=cap.width)
    built = list(cap.components)
    # match, first drawn occurrence of each built name wins
    matched: dict[str, DrawnComp] = {}
    name_of: dict[int, str] = {}
    for dc in lay.comps:
        b = match_name(dc, built)
        if b is None:
            shown = dc.name + ("…" if dc.wrapped else "")
            if not (not dc.ancestors and dc.box.w > 0.98 and dc.box.h > 0.98):
                # (a name on the whole drawing is its title, not a part to find)
                d.add("missing", f"◆{shown} is drawn, but nothing in the build is tagged with that name")
            continue
        name_of[id(dc)] = b
        matched.setdefault(b, dc)
        c = cap.components[b]
        if not c.visible and matched[b] is dc:
            if c.contents:
                d.add("hidden", f"◆{b} has no box of its own at {cap.width}px (display: contents); "
                                f"its children are laid out in its parent")
            else:
                d.add("hidden", f"◆{b} is drawn in @{lay.name} but hidden at {cap.width}px")

    # built components the block leaves out
    other_blocks = {match_name(dc, built) for o in all_layouts if o is not lay for dc in o.comps}
    for name, c in cap.components.items():
        if name in matched or not c.visible:
            continue
        where = f" (inside {c.parent})" if c.parent else ""
        if name in other_blocks:
            d.add("shown", f"{name} is visible at {cap.width}px{where}, but @{lay.name} leaves it out: hide it here")
        else:
            d.add("extra", f"{name} is in the build{where} but not in the drawing")

    vis = {n: dc for n, dc in matched.items() if cap.components[n].visible}

    def nm(dc: DrawnComp) -> str | None:
        return name_of.get(id(dc))

    # containment, both ways
    for n, dc in vis.items():
        par = next((nm(a) for a in dc.ancestors if nm(a) in vis), None)
        if par and not _built_inside(cap, n, par):
            rel = relation(cap.components[n].box, cap.components[par].box)
            how = f"; it's {rel} it" if rel else ""
            d.add("containment", f"◆{n} should be inside ◆{par}, but the build puts it outside{how}")
        drawn_anc = {nm(a) for a in dc.ancestors}
        for q in cap.components[n].ancestors:
            if q in vis and q not in drawn_anc and q != par:
                dq = vis[q]
                rel = relation(dc.box, dq.box, eps=0.005)
                how = f" ({rel} it)" if rel else ""
                d.add("containment", f"◆{n} is inside ◆{q} in the build; the drawing has it outside{how}")
                break

    # order: neighbours under the same drawn parent, compared left/right and above/below
    groups: dict[str | None, list[str]] = {}
    for n, dc in vis.items():
        par = next((nm(a) for a in dc.ancestors if nm(a) in vis), None)
        groups.setdefault(par, []).append(n)
    reported: set[frozenset] = set()
    wrong: dict[tuple[str, str, str | None], list[str]] = {}
    for par, names in groups.items():
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                if "fixed" in (cap.components[a].pos, cap.components[b].pos):
                    continue  # pinned to the viewport: its place in the flow isn't comparable
                da, db = vis[a].box, vis[b].box
                want = relation(da, db, eps=0.005)
                if want is None:
                    continue
                # only neighbours: nothing else in the group sits between them that way
                between = any(relation(da, vis[c].box, eps=0.005) == want and relation(vis[c].box, db, eps=0.005) == want
                              for c in names if c not in (a, b))
                if between:
                    continue
                got = relation(cap.components[a].box, cap.components[b].box)
                if got != want and frozenset((a, b)) not in reported:
                    reported.add(frozenset((a, b)))
                    wrong.setdefault((a, want, got), []).append(b)
    # one line per hub: "◆A should be left of ◆B, ◆C; the build has them above it"
    hits: dict[str, int] = {}
    for (a, want, got), bs in wrong.items():
        for b in bs:
            hits[a] = hits.get(a, 0) + 1
            hits[b] = hits.get(b, 0) + 1
    lines: dict[tuple[str, str, str | None], list[str]] = {}
    for (a, want, got), bs in wrong.items():
        for b in bs:
            if hits[b] > hits[a]:
                lines.setdefault((b, FLIP[want], FLIP.get(got) if got else None), []).append(a)
            else:
                lines.setdefault((a, want, got), []).append(b)
    for (a, want, got), others in lines.items():
        them = ", ".join(f"◆{o}" for o in others)
        if got is None:
            got_s = "in the build they overlap"
        elif len(others) > 1:
            got_s = f"the build has it {got} them"
        else:
            got_s = f"the build has it {got} {them}"
        d.add("order", f"◆{a} should be {want} {them}; {got_s}")

    # widths: shares within each drawn row, then page share for big things
    for row in lay.rows:
        names = [nm(dc) for dc in row.comps]
        names = [n for n in names if n in vis]
        names = list(dict.fromkeys(names))
        if len(names) < 2:
            continue
        boxes = [cap.components[n].box for n in names]
        if any(relation(x, y) not in ("left of", "right of") for x, y in zip(boxes, boxes[1:])):
            continue  # not side by side in the build; order already says so
        dw = [vis[n].box.w for n in names]
        bw = [b.w for b in boxes]
        for n, x, y in zip(names, dw, bw):
            ds, bs = x / sum(dw), y / sum(bw)
            if abs(ds - bs) > tol:
                d.add("width", f"◆{n} takes {round(100 * bs)}% of its row in the build; drawn {round(100 * ds)}%"
                               f" (row: {', '.join(names)})")
    for n, dc in vis.items():
        dfrac = dc.box.w
        bfrac = cap.components[n].box.w / cap.vw
        if dfrac >= 0.5 and dfrac - bfrac > tol:
            d.add("width", f"◆{n} is {round(100 * bfrac)}% of the page wide in the build; drawn {round(100 * dfrac)}%")
    for n in notices(cap):
        d.add("notice", n)
    return d


def diff_all(layouts: list[DrawnLayout], caps: dict[tuple[str, int], Capture], states: list[str],
             widths: list[int], tol: float = 0.10) -> list[BlockDiff]:
    out = []
    for lay in layouts:
        tgt = block_target(lay.name, states, widths, only_block=len(layouts) == 1)
        if isinstance(tgt, str):
            out.append(BlockDiff(block=lay.name, skipped=tgt))
            continue
        cap = caps.get(tgt)
        if cap is None:
            out.append(BlockDiff(block=lay.name, skipped=f"@{lay.name}: no capture for {tgt[0]} at {tgt[1]}px"))
            continue
        out.append(compare(lay, cap, layouts, tol))
    return out


def render_diff(diffs: list[BlockDiff], drawing: str) -> str:
    lines = [f"against {drawing}"]
    total = 0
    for d in diffs:
        if d.skipped:
            lines.append(f"@{d.block}: skipped ({d.skipped})")
            continue
        head = f"@{d.block} vs {d.state} @ {d.width}px"
        if not d.items:
            lines.append(f"{head}: matches the drawing")
            continue
        lines.append(f"{head}: {len(d.items)} difference{'s' if len(d.items) != 1 else ''}")
        lines.extend(f"  - {i['kind']}: {i['text']}" for i in d.items)
        total += len(d.items)
    return "\n".join(lines)
