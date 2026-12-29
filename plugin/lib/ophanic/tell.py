"""ophanic tell: a settled outline as written build instructions.

    ophanic tell chat.outline

People settle a layout faster by looking at it. The model that builds the page follows it
better in words. So argue over the drawing, then hand the builder this. It's fixed code: the
same outline always gives the same instructions, and unlike a drawing it never runs out of
room and wraps a row.
"""
from __future__ import annotations

from .draw import Node, parse_outline

COUNT = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}


def tell(src: str) -> str:
    title, bps = parse_outline(src)
    out = [f"# {title}", ""] if title else []
    for bp in bps:
        if len(bps) > 1:
            out += [f"@{bp.name}", ""]
        out += _tell(bp.roots) + [""]
    return "\n".join(out).rstrip() + "\n"


def _tell(roots: list[Node]) -> list[str]:
    out: list[str] = []
    ids: dict[int, str] = {}

    def name(n: Node) -> str:
        if n.name:
            return n.name.strip('"')
        return ids.setdefault(id(n), f"group {len(ids) + 1} (no name of its own)")

    def walk(label: str, kids: list[Node], row: bool) -> None:
        names = [name(c) for c in kids]
        if len(kids) == 1:
            out.append(f"- {label} contains only {names[0]}.")
        elif row:
            n, total = COUNT.get(len(kids), str(len(kids))), sum(c.weight for c in kids)
            each = ", ".join(f"{m} ({100 * c.weight / total:.0f}% of the width)" for m, c in zip(names, kids))
            stay = "Both" if len(kids) == 2 else f"All {n}"
            out.append(f"- {label}: {n} side by side in one single row, left to right: {each}. "
                       f"{stay} stay on the same line; never wrap them.")
        else:
            wide = "the page" if label == "The page" else label
            out.append(f"- {label}: stacked, top to bottom, each the full width of {wide}: {', then '.join(names)}.")
        for c, m in zip(kids, names):
            said = [t.strip() for t in c.text + c.after if t.strip()]
            if said:
                out.append(f"- {m} shows: {' / '.join(said)}")
            if c.children:
                walk(m, c.children, c.row)

    if roots:
        walk("The page", roots, False)
    return out
