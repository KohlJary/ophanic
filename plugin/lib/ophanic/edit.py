"""ophanic edit: change a drawing by saying what moves, not by writing it again.

    ophanic edit inbox.outline 'move ◆People left of ◆Inbox; size ◆People 2'

The outline is the source; each command changes its tree and the drawing is
rendered from the result. Nothing the command doesn't name can move.

    move X left of Y       also: right of, above, below, into Y (last), into Y first
    add X left of Y        same places; `add X 2 | text above Y` sets its share and text
    remove X
    swap X Y
    rename X to Y
    size X 3               X's share of its row (stacked in a named box: size that box)
    text X | line          replaces the text in X's box (nothing after | clears it)
    undo                   takes back the last edit

A command applies at every breakpoint that has the boxes it names; `@phone remove X`
applies at one. Left of / right of puts boxes side by side at the first breakpoint
(or the one named); elsewhere, where a phone stacks them, it sets the order.
Names match without ◆, quotes or case. One bad command and nothing is changed.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .draw import Breakpoint, DrawError, Node, draw, parse_outline

PLACES = {"left of": "left", "right of": "right", "above": "above", "below": "below", "into": "into",
          "before": "before", "after": "after"}
_PLACE = r"(?P<place>left[ -]of|right[ -]of|above|below|before|after|into)\s+(?P<ref>.+?)(?P<first>\s+first)?"
_MOVE = re.compile(rf"(?P<x>.+?)\s+(?:to\s+(?:the\s+)?)?{_PLACE}$", re.I)
_ADD = re.compile(rf"(?P<x>\"[^\"]+\"|[^\s|]+)(?P<row>\s+row)?(?:\s+(?P<w>\d+(?:\.\d+)?))?(?:\s*\|\s*(?P<text>.*?))?\s+{_PLACE}$", re.I)
HISTORY = 50
NOTES: list[str] = []  # commands that applied but changed nothing, from the last edit


class EditError(DrawError):
    pass


def _key(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip().strip('"').lstrip("◆").rstrip("▸> ").strip()).lower()


def _walk(kids: list[Node], parent: Node | None):
    for n in kids:
        yield n, kids, parent
        yield from _walk(n.children, n)


def _find(bp: Breakpoint, name: str):
    """(node, its siblings, its parent) or None; two boxes of one name is an error, not a guess."""
    hits = [h for h in _walk(bp.roots, None) if h[0].name and _key(h[0].name) == _key(name)]
    if not hits and re.search(r"\srow$", name.strip(), re.I):  # the outline line reads `Cards row`, so people say it
        return _find(bp, name.strip()[:-3])
    if len(hits) > 1:
        raise EditError(f"@{bp.name} has {len(hits)} boxes called {name.strip()}; rename one, or edit the outline")
    return hits[0] if hits else None


def _prune(bp: Breakpoint) -> None:
    """Drop unnamed groups an edit left empty, and unwrap ones left holding a single box."""
    def clean(kids: list[Node]) -> list[Node]:
        out = []
        for n in kids:
            had = bool(n.children)
            n.children = clean(n.children)
            if not n.name and not n.text and had and len(n.children) < 2:
                for c in n.children:
                    c.weight = n.weight
                out += n.children
            else:
                out.append(n)
        return out
    bp.roots = clean(bp.roots)


def _put(bp: Breakpoint, x: Node, place: str, ref: str, first: bool, main: bool) -> None:
    y, kids, parent = _find(bp, ref)
    if place == "into":
        y.children.insert(0 if first else len(y.children), x)
        return
    in_row = bool(parent and parent.row)
    before = place in ("left", "above", "before")
    side = place in ("left", "right")
    if place in ("before", "after") or side == in_row or (side and not main):
        kids.insert(kids.index(y) + (0 if before else 1), x)
        return
    # the other direction: x and y become a group in y's place, with y's share of the row
    group = Node(name=None, component=False, row=side, weight=y.weight, line=y.line)
    kids[kids.index(y)] = group
    y.weight = 1.0
    group.children = [x, y] if before else [y, x]


def _in_row(bp: Breakpoint, name: str) -> Node | None:
    """The box itself if it sits in a row, or the unnamed column it's stacked in."""
    x, _, parent = _find(bp, name)
    if parent and parent.row:
        return x
    if parent and parent.name is None:
        for n, _, above in _walk(bp.roots, None):
            if n is parent and above and above.row:
                return n
    return None


def _new(m: re.Match) -> Node:
    raw = m["x"].lstrip("◆")
    quoted = raw.startswith('"')
    name = raw.strip('"')
    return Node(name=name, component=not quoted and name[:1].isupper(), row=bool(m["row"]),
                weight=float(m["w"] or 1), text=[m["text"].strip()] if m["text"] else [])


def _copy(n: Node) -> Node:
    return Node(name=n.name, component=n.component, row=n.row, weight=n.weight, text=list(n.text))


def apply(bps: list[Breakpoint], command: str) -> None:
    cmd = command.strip()
    only = None
    if cmd.startswith("@"):
        only, _, cmd = cmd[1:].partition(" ")
        if only not in {b.name for b in bps}:
            raise EditError(f"no @{only} here; there is " + ", ".join("@" + b.name for b in bps))
        cmd = cmd.strip()
    verb, _, rest = cmd.partition(" ")
    verb, rest = verb.lower(), rest.strip()
    scope = [b for b in bps if only in (None, b.name)]

    def need(*names: str) -> list[Breakpoint]:
        found = [b for b in scope if all(_find(b, n) for n in names)]
        if not found:
            lost = [n.strip() for n in names if not any(_find(b, n) for b in scope)] or [" with ".join(names)]
            have = sorted({n.name for b in scope for n, _, _ in _walk(b.roots, None) if n.name})
            raise EditError(f"`{command.strip()}`: no box called {', '.join(lost)}; there is {', '.join(have)}")
        return found

    if verb in ("move", "add"):
        m = (_MOVE if verb == "move" else _ADD).match(rest)
        if not m:
            raise EditError(f"`{command.strip()}`: say where, like `{verb} X left of Y`, `above Y` or `into Y`")
        place = PLACES[re.sub(r"[ -]+", " ", m["place"].lower())]
        for b in need(m["x"], m["ref"]) if verb == "move" else need(m["ref"]):
            if verb == "move":
                x, kids, _ = _find(b, m["x"])
                y = _find(b, m["ref"])[0]
                if x is y or any(n is y for n, _, _ in _walk(x.children, x)):
                    raise EditError(f"`{command.strip()}`: {m['ref'].strip()} is inside {m['x'].strip()}")
                kids.remove(x)
            else:
                if _find(b, m["x"]):
                    raise EditError(f"`{command.strip()}`: @{b.name} already has {m['x']}; use move")
                x = _copy(_new(m))
            _put(b, x, place, m["ref"], bool(m["first"]), main=b is scope[0])
    elif verb in ("remove", "delete"):
        for b in need(rest):
            x, kids, parent = _find(b, rest)
            if parent is None and len(kids) == 1:
                raise EditError(f"`{command.strip()}`: that's the whole @{b.name} drawing")
            kids.remove(x)
    elif verb == "swap":
        names = re.split(r"\s+(?:and|with)\s+|\s+", rest) if '"' not in rest else re.findall(r'"[^"]+"|[^\s"]+', rest)
        names = [n for n in names if n.lower() not in ("and", "with")]
        if len(names) != 2:
            raise EditError(f"`{command.strip()}`: swap takes two names")
        for b in need(*names):
            (x, kx, _), (y, ky, _) = _find(b, names[0]), _find(b, names[1])
            if any(n is y for n, _, _ in _walk(x.children, x)) or any(n is x for n, _, _ in _walk(y.children, y)):
                raise EditError(f"`{command.strip()}`: one is inside the other")
            i, j = kx.index(x), ky.index(y)
            kx[i], ky[j] = y, x
            if kx is not ky:
                x.weight, y.weight = y.weight, x.weight  # each takes the size of the place it lands in
    elif verb == "rename":
        m = re.match(r"(.+?)\s+to\s+(.+)$", rest, re.I)
        if not m:
            raise EditError(f"`{command.strip()}`: say `rename X to Y`")
        for b in need(m[1]):
            x = _find(b, m[1])[0]
            x.name, x.component = m[2].strip().strip('"').lstrip("◆"), not m[2].startswith('"') and m[2].lstrip("◆")[:1].isupper()
    elif verb == "size":
        m = re.match(r"(.+?)\s+(?:to\s+)?(\d+(?:\.\d+)?)$", rest)
        if not m or float(m[2]) <= 0:
            raise EditError(f"`{command.strip()}`: say `size X 2`, its share of its row")
        # a stacked box can't have a share; when its column has no name of its own, that's what was meant
        rows = [n for b in need(m[1]) if (n := _in_row(b, m[1]))]
        if not rows:
            NOTES.append(f"`{command.strip()}` did nothing: {m[1].strip()} is stacked, not in a row; "
                         "size the box in the row that holds it")
        for n in rows:
            n.weight = float(m[2])
    elif verb == "text":
        name, bar, text = rest.partition("|")
        if not bar:
            raise EditError(f"`{command.strip()}`: say `text X | the line`")
        for b in need(name):
            _find(b, name)[0].text = [text.strip()] if text.strip() else []
    else:
        raise EditError(f"`{command.strip()}`: I know move, add, remove, swap, rename, size, text and undo")
    for b in scope:
        _prune(b)


def to_outline(title: str | None, bps: list[Breakpoint]) -> str:
    out = [f"# {title}"] if title else []

    def write(n: Node, depth: int) -> None:
        pad = "  " * depth
        weight = f" {n.weight:g}" if n.weight != 1 else ""
        if n.name is None:
            head = "row" if n.row else '""'
        else:
            plain = not n.component and (n.name[:1].isupper() or n.name[:1] in "@|#" or not n.name or re.search(r"[|\d>▸]|^row\b", n.name))
            head = (f'"{n.name}"' if plain else n.name) + (" row" if n.row else "")
        out.append(pad + head + weight + (" >" if n.zoom else ""))
        out.extend(f"{pad}  | {t}" for t in n.text)
        for c in n.children:
            write(c, depth + 1)
    for b in bps:
        out.append(f"@{b.name} {b.width}")
        for r in b.roots:
            write(r, 0)
    return "\n".join(out) + "\n"


def split_commands(text: str) -> list[str]:
    """One command per line or `;`. A whole `ophanic edit FILE '...'` line, which is what
    models tend to write back, counts as the commands inside it."""
    text = re.sub(r"""^\s*(?:\$\s*)?ophanic edit \S+ (['"])(.*)\1\s*$""", r"\2", text, flags=re.M)
    return [c.strip() for c in re.split(r"[;\n]", text) if c.strip()]


def edit(src: str, commands: list[str]) -> str:
    """The outline after the commands. All of them apply, or a DrawError and none do."""
    NOTES.clear()
    title, bps = parse_outline(src)
    for c in commands:
        apply(bps, c)
    out = to_outline(title, bps)
    draw(out)
    return out


def edit_file(path: Path, commands: list[str]) -> str:
    """Edit an outline file in place, keeping what it was for `undo`."""
    src = path.read_text(encoding="utf-8")
    past = path.with_name(f".{path.name}.undo")
    try:
        old = json.loads(past.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = []
    if [c.lower() for c in commands] == ["undo"]:
        if not old:
            raise EditError("nothing to undo")
        out = old.pop()
    else:
        out = edit(src, commands)
        old.append(src)
    path.write_text(out, encoding="utf-8")
    past.write_text(json.dumps(old[-HISTORY:]), encoding="utf-8")
    return out
