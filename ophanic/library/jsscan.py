"""Just enough JS/TS lexing to find structure without a parser.

`mask(src)` returns a copy of the source, the same length and with the same
line breaks, where comments, string and template contents and regex literals
are blanked to spaces. Brackets in the masked text then balance the way the
code does, so the scanner can match them, while slices of the original at the
same positions still give the real text (a type like `'primary' | 'ghost'`).

A quote opens a string only where an expression can start (after `=`, `(`,
`:`, `return` and so on). After a word character it's an apostrophe in JSX
text (`<p>Don't</p>`) and stays text. Strings never run past a line break.
"""
from __future__ import annotations

import re

# a quote after one of these (or at the start) opens a string
_EXPR_START = set("=([{,:;!&|?+-*%<>~^")
# a slash after one of these opens a regex literal (not '<': that's `</div>`)
_REGEX_START = set("=([{,:;!&|?+-*%~^")
_SPECIAL = re.compile(r"[/'\"`{}]")
_TRAIL_WORD = re.compile(r"[\w$]+$")
_KEYWORDS = {"return", "case", "from", "import", "typeof", "in", "of", "export",
             "default", "else", "await", "yield", "throw", "new", "void", "delete"}


def mask(src: str) -> str:
    out = list(src)
    n = len(src)
    i = 0
    depth = 0
    tmpl: list[int] = []  # brace depth where each open template `${` sits
    prev = ""             # last significant code character
    word = ""             # last identifier/keyword seen in code

    def blank(a: int, b: int) -> None:
        for k in range(a, min(b, n)):
            if out[k] != "\n":
                out[k] = " "

    def template(j: int) -> int:
        """Blank template text from j; return where code resumes."""
        nonlocal depth
        start = j
        while j < n:
            c = src[j]
            if c == "\\":
                j += 2
                continue
            if c == "`":
                blank(start, j)
                return j + 1
            if c == "$" and j + 1 < n and src[j + 1] == "{":
                blank(start, j)
                depth += 1
                tmpl.append(depth)
                return j + 2
            j += 1
        blank(start, n)
        return n

    special = _SPECIAL
    while i < n:
        mt = special.search(src, i)
        j = mt.start() if mt else n
        if j > i:  # plain code: only the last significant char and word matter
            seg = src[i:j].rstrip()
            if seg:
                prev = seg[-1]
                if prev.isalnum() or prev in "_$":
                    wm = _TRAIL_WORD.search(seg)
                    word = wm.group(0) if wm else ""
                else:
                    word = ""
            i = j
            if i >= n:
                break
        c = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if c == "/" and nxt == "/":
            j = src.find("\n", i)
            j = n if j < 0 else j
            blank(i, j)
            i = j
            continue
        if c == "/" and nxt == "*":
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            blank(i, j)
            i = j
            continue
        if c in "'\"" and (prev == "" or prev in _EXPR_START or word in _KEYWORDS):
            j = i + 1
            while j < n and src[j] != c and src[j] != "\n":
                j += 2 if src[j] == "\\" else 1
            blank(i + 1, j)
            i = j + 1
            prev, word = c, ""
            continue
        if c == "`":
            i = template(i + 1)
            prev, word = "`", ""
            continue
        if c == "/" and (prev in _REGEX_START or word in _KEYWORDS):
            j = i + 1
            in_class = False
            while j < n and src[j] != "\n":
                ch = src[j]
                if ch == "\\":
                    j += 2
                    continue
                if ch == "[":
                    in_class = True
                elif ch == "]":
                    in_class = False
                elif ch == "/" and not in_class:
                    break
                j += 1
            if j < n and src[j] == "/":
                blank(i + 1, j)
                i = j + 1
                prev, word = "/", ""
                continue
            # no closing slash on the line: it was division after all
        if c == "{":
            depth += 1
        elif c == "}":
            if tmpl and tmpl[-1] == depth:
                tmpl.pop()
                depth -= 1
                i = template(i + 1)
                prev, word = "`", ""
                continue
            depth -= 1
        prev, word = c, ""
        i += 1
    return "".join(out)


_OPEN = "([{"
_CLOSE = ")]}"


def match(masked: str, i: int) -> int:
    """Index of the bracket closing the one at i (or len-1 if it never closes)."""
    depth = 0
    for j in range(i, len(masked)):
        c = masked[j]
        if c in _OPEN:
            depth += 1
        elif c in _CLOSE:
            depth -= 1
            if depth == 0:
                return j
    return len(masked) - 1


def match_angle(masked: str, i: int) -> int:
    """Index of the `>` closing a type-argument `<` at i (ignores `=>`)."""
    depth = 0
    j = i
    while j < len(masked):
        c = masked[j]
        if c == "<":
            depth += 1
        elif c == ">" and masked[j - 1] != "=":
            depth -= 1
            if depth == 0:
                return j
        elif c in _OPEN:
            j = match(masked, j)
        elif c in ";":
            return -1
        j += 1
    return -1


def split_top(masked: str, start: int, end: int, seps: str = ",") -> list[tuple[int, int]]:
    """Spans of [start, end) split at depth-0 separators (brackets and <>)."""
    spans = []
    depth = 0
    angle = 0
    a = start
    for j in range(start, end):
        c = masked[j]
        if c in _OPEN:
            depth += 1
        elif c in _CLOSE:
            depth -= 1
        elif c == "<":
            angle += 1
        elif c == ">" and masked[j - 1] != "=" and angle:
            angle -= 1
        elif c in seps and depth == 0 and angle == 0:
            spans.append((a, j))
            a = j + 1
    spans.append((a, end))
    return [(x, y) for x, y in spans if masked[x:y].strip()]


def depth_map(masked: str) -> list[int]:
    """Bracket depth at each position (before the character there)."""
    out = [0] * (len(masked) + 1)
    d = 0
    for j, c in enumerate(masked):
        out[j] = d
        if c in _OPEN:
            d += 1
        elif c in _CLOSE:
            d = max(0, d - 1)
    out[len(masked)] = d
    return out


_NEXT_STMT = re.compile(r"\n(?=[A-Za-z_$@])")


def expr_end(masked: str, i: int) -> int:
    """End of an expression starting at i: a `;`, `,` or unmatched closer at
    depth 0, or a new unindented line (the next statement)."""
    depth = 0
    n = len(masked)
    j = i
    while j < n:
        c = masked[j]
        if c in _OPEN:
            depth += 1
        elif c in _CLOSE:
            depth -= 1
            if depth < 0:
                return j
        elif depth == 0 and c in ";,":
            return j
        elif depth == 0 and c == "\n" and j + 1 < n and (masked[j + 1].isalpha() or masked[j + 1] in "_$@"):
            return j
        j += 1
    return n


def skip_ws(masked: str, i: int) -> int:
    while i < len(masked) and masked[i].isspace():
        i += 1
    return i
