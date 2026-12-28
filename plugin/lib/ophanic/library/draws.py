"""`ophanic library --drawings`: a tiny Ophanic box per component, only when
its returned JSX is plain enough to read without guessing. Any child that is
a conditional, a map or a render prop (an `{...}` holding JSX) means "unsure",
and unsure means no drawing."""
from __future__ import annotations

import re

from .jsscan import match, skip_ws

MAX_BOXES = 10
MAX_DEPTH = 3
WIDTH = 44


class Unsure(Exception):
    pass


def _return_root(m: str, body: tuple[int, int]) -> int | None:
    a, b = body
    a = skip_ws(m, a)
    if m[a:a + 1] == "{":  # block: the last return at the block's own depth
        depth = 0
        last = None
        j = a
        while j < b:
            c = m[j]
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
            elif depth == 1 and m.startswith("return", j) and not (m[j - 1].isalnum() or m[j - 1] in "_$"):
                last = j + 6
            j += 1
        if last is None:
            return None
        a = last
    j = skip_ws(m, a)
    while m[j:j + 1] == "(":
        j = skip_ws(m, j + 1)
    return j if m[j:j + 1] == "<" else None


def _parse(src, m: str, i: int, count: list[int]) -> tuple[dict, int]:
    """Parse the element at i; returns (node, index after it)."""
    t = src.text
    count[0] += 1
    if count[0] > 60:
        raise Unsure()
    j = i + 1
    if m[j:j + 1] == ">":
        tag = ""
        j += 1
    else:
        mt = re.match(r"[A-Za-z][\w.:-]*", m[j:j + 100])
        if not mt:
            raise Unsure()
        tag = mt.group(0)
        j += mt.end()
        while j < len(m):
            c = m[j]
            if c == "{":
                j = match(m, j) + 1
                continue
            if m.startswith("/>", j):
                return {"tag": tag, "children": [], "text": []}, j + 2
            if c == ">":
                j += 1
                break
            if c == "<":
                raise Unsure()
            j += 1
    node = {"tag": tag, "children": [], "text": []}
    while j < len(m):
        if m.startswith("</", j):
            end = m.find(">", j)
            if end < 0:
                raise Unsure()
            return node, end + 1
        c = m[j]
        if c == "<":
            child, j = _parse(src, m, j, count)
            node["children"].append(child)
            continue
        if c == "{":
            k = match(m, j)
            inner = m[j + 1:k]
            if "<" in inner and re.search(r"<[A-Za-z>]", inner):
                raise Unsure()
            if inner.strip():
                expr = re.sub(r"\s+", " ", t[j + 1:k].strip())
                head = re.match(r"[\w$.?]+", expr)
                label = head.group(0) if head else expr[:16]
                node["text"].append("{" + label + ("…" if label != expr else "") + "}")
            j = k + 1
            continue
        k = j
        while k < len(m) and m[k] not in "<{":
            k += 1
        text = re.sub(r"\s+", " ", t[j:k]).strip()
        if text:
            node["text"].append(text[:30])
        j = k
    raise Unsure()


def _outline(node: dict, depth: int, lines: list[str], boxes: list[int]) -> None:
    for ch in node["children"]:
        tag = ch["tag"]
        pad = "  " * depth
        if tag == "" or (tag[0].islower() and not ch["children"] and not ch["text"]):
            if tag == "" and ch["children"]:
                _outline(ch, depth, lines, boxes)
            continue
        boxes[0] += 1
        if boxes[0] > MAX_BOXES:
            raise Unsure()
        label = tag if tag[0].isupper() else f'"{tag}"'
        text = " ".join(ch["text"])
        lines.append(f"{pad}{label}" + (f" | {text}" if text else ""))
        if tag[0].islower() and ch["children"]:
            if depth >= MAX_DEPTH:
                raise Unsure()
            _outline(ch, depth + 1, lines, boxes)


def drawing_for(comp) -> str | None:
    body = getattr(comp, "_body", None)
    if not body or not body[1]:
        return None
    src, span = body
    m = src.m
    i = _return_root(m, span)
    if i is None:
        return None
    try:
        root, _ = _parse(src, m, i, [0])
        if root["tag"][:1].isupper():  # renders another component: draw that as the child
            root = {"tag": "", "children": [root], "text": []}
        lines = [comp.name + (" | " + " ".join(root["text"]) if root["text"] else "")]
        _outline(root, 1, lines, [0])
    except (Unsure, IndexError):
        return None
    from ..draw import DrawError, draw
    try:
        return draw(f"@default {WIDTH}\n" + "\n".join(lines))
    except DrawError:
        return None
