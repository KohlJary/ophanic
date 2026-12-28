"""Contracts: the slot a component is registered under.

Plugin systems and routers register components by role:
`registerEmbed({ Inline: EventInline, Preview: EventPreviewWrap })`,
`registerView({ render: (p) => createElement(MusicView, ...) })`,
`{ path: '/a', component: SettingsPage }`. Components that fill the same slot
are a family (one per plugin, kind or route), built to one contract on purpose,
not the same thing built twice.

The value is often a wrapper (a local function, or an inline arrow) that
renders the one component it stands for, so a wrapper's slot passes to that
component. Slots are named by the register call and the key, normalized so
the same role reads the same: registerEmbed + Inline or renderInline is
`embed:inline`; registerView + View or render is `view`.
"""
from __future__ import annotations

import re
from pathlib import Path

from .jsscan import expr_end, mask

IDENT = r"[A-Za-z_$][\w$]*"
_PROP = re.compile(rf"(?<![\w$.])({IDENT})\s*:\s*([A-Z][\w$]*)\s*(?=[,}}\n])")
_ARROW_PROP = re.compile(rf"(?<![\w$.])({IDENT})\s*:\s*(?:async\s*)?(?:\([^()]*\)|{IDENT})\s*(?::\s*[^=]+?)?=>")
_SKIP_KEYS = {"type", "kind", "label", "name", "title", "id", "default", "children", "icon", "placeholder",
              "fallback"}


def _rendered(body: str, names: set[str]) -> set[str]:
    return {n for n in re.findall(r"(?:<|createElement\(\s*|\b)([A-Z][\w$]*)\b", body) if n in names}


def _def_body(text: str, name: str) -> str | None:
    """A definition of name (top level or nested): its lines, up to the next
    line indented no deeper than the definition itself."""
    m = re.search(rf"^([ \t]*)(?:export\s+)?(?:(?:async\s+)?function\s+{re.escape(name)}\b|"
                  rf"(?:const|let|var)\s+{re.escape(name)}\b)", text, re.M)
    if not m:
        return None
    indent = len(m.group(1).expandtabs())
    lines = text[m.start():].split("\n")
    out = [lines[0]]
    for ln in lines[1:]:
        if ln.strip() and len(ln) - len(ln.lstrip()) <= indent and not ln.strip().startswith((")", "}", "]")):
            break
        out.append(ln)
        if len(out) > 120:
            break
    return "\n".join(out)


def _callee(m: str, pos: int) -> str | None:
    """The function whose call encloses pos (skipping the object literal)."""
    depth = 0
    k = pos - 1
    stop = max(0, pos - 4000)
    while k >= stop:
        c = m[k]
        if c in ")]}":
            depth += 1
        elif c in "([{":
            if depth:
                depth -= 1
            elif c == "(":
                name = re.search(rf"({IDENT})\s*(?:\?\.)?\s*$", m[max(0, k - 80):k])
                return name.group(1) if name else None
        k -= 1
    return None


def slot_name(callee: str | None, key: str) -> str:
    k = key[6:] if key.startswith("render") and len(key) > 6 else key
    k = k.lower()
    if callee and callee.startswith(("register", "define", "add")):
        role = re.sub(r"^(register|define|add)", "", callee).lower()
        if role:
            if k in ("", "render", "component", "element", role):
                return role
            return f"{role}:{k}"
    return k


def find_contracts(names: set[str], texts: list[tuple[Path, str]]) -> dict[str, set[str]]:
    """component name -> slots it's registered under, across the given files."""
    out: dict[str, set[str]] = {}
    for _path, text in texts:
        if ":" not in text:
            continue
        masked = None
        hits: list[tuple[int, str, set[str]]] = []
        for mt in _PROP.finditer(text):
            key, value = mt.group(1), mt.group(2)
            if key in _SKIP_KEYS:
                continue
            if value in names:
                targets = {value}
            else:
                body = _def_body(text, value)
                targets = (_rendered(body, names) - {value}) if body else set()
            if len(targets) == 1:  # a wrapper stands for one component
                hits.append((mt.start(), key, targets))
        for mt in _ARROW_PROP.finditer(text):
            key = mt.group(1)
            if key in _SKIP_KEYS:
                continue
            if masked is None:
                masked = mask(text)
            end = expr_end(masked, mt.end())
            targets = _rendered(text[mt.end():end], names)
            if len(targets) == 1:
                hits.append((mt.start(), key, targets))
        if not hits:
            continue
        if masked is None:
            masked = mask(text)
        for pos, key, targets in hits:
            slot = slot_name(_callee(masked, pos), key)
            for t in targets:
                out.setdefault(t, set()).add(slot)
    return out
