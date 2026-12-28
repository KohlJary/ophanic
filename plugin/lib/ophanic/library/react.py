"""Find the React components in a .tsx/.jsx/.js file: the exported ones, and the
ones defined in it without an export (export "local").

For each one: its name, default or named export, props (from the props
type when it can be found, in the file, through a relative import, or by a
unique name anywhere in the scan, else from the destructured parameter), a
one-line purpose (the leading JSDoc or comment, else derived from the name and
what it renders) and the components and elements it renders. No layouts: this
is an index, so names, props and purpose are what matter, and it reads the
code with a masking lexer (jsscan) instead of guessing at patterns.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .jsscan import depth_map, expr_end, mask, match, match_angle, skip_ws, split_top
from .model import Component, Prop

EXTENSIONS = (".tsx", ".jsx", ".js")

IDENT = r"[A-Za-z_$][\w$]*"
_FUNC = re.compile(rf"^[ \t]*(export\s+)?(default\s+)?(?:async\s+)?function\b\s*\*?\s*({IDENT})?\s*", re.M)
_VAR = re.compile(rf"^[ \t]*(export\s+)?(?:declare\s+)?(?:const|let|var)\s+({IDENT})\s*", re.M)
_CLASS = re.compile(rf"^[ \t]*(export\s+)?(default\s+)?(?:abstract\s+)?class\s+({IDENT})?\s*(?:<[^{{]*?>)?\s*extends\s+([\w$.]+)\s*", re.M)
_EXPORT_LIST = re.compile(r"^[ \t]*export\s+(?:type\s+)?\{([^}]*)\}\s*(from\b)?", re.M)
_EXPORT_DEFAULT = re.compile(r"^[ \t]*export\s+default\s+(?!function\b|class\b|async\b|abstract\b)", re.M)
_INTERFACE = re.compile(rf"^[ \t]*(?:export\s+)?(?:declare\s+)?interface\s+({IDENT})\s*(<[^{{]*?>)?\s*(?:extends\s+([^{{]+))?\{{", re.M)
_TYPE = re.compile(rf"^[ \t]*(?:export\s+)?(?:declare\s+)?type\s+({IDENT})\s*(<[^=]*?>)?\s*=", re.M)
_IMPORT = re.compile(r"^[ \t]*import\s+(?:type\s+)?([^;]*?)\s+from\s+(['\"])([^'\"]+)\2", re.M)
# JSX: a tag where an expression or a child can start (not `useState<T>`)
_JSX = re.compile(r"(?:^|[(\[{,:?=>]|&&|\|\||\breturn)\s*<(?:[A-Za-z][\w.:-]*[\s/>]|>)", re.M)
_TAG = re.compile(r"(?<![\w$.<])<([A-Za-z][\w.]*)(?=[\s/>])")
_MEMBER = re.compile(r"^\s*(?:readonly\s+)?(['\"]?)([A-Za-z_$][\w$-]*)\1\s*(\?)?\s*(:|\(|<)")
_WRAPPERS = {"forwardRef", "memo", "observer", "React.forwardRef", "React.memo"}
_PASS_TYPES = {"Readonly", "React.PropsWithChildren", "PropsWithChildren", "Partial", "Required",
               "React.PropsWithRef", "PropsWithRef"}
_DOM_TYPE = re.compile(r"(HTMLAttributes|HTMLProps|ComponentProps\w*|SVGProps|AriaAttributes|DOMAttributes|ElementProps)\b")
_NOISE_COMMENT = re.compile(r"^(eslint|@ts-|prettier|biome|istanbul|c8|jshint|global\b|SPDX|copyright|\(c\))", re.I)
# global types that say nothing about props (and must never resolve to a
# same-named local type somewhere else in the scan)
BUILTIN_TYPES = {"Record", "Array", "ReadonlyArray", "Map", "Set", "WeakMap", "Promise", "Function", "Object",
                 "String", "Number", "Boolean", "unknown", "any", "object", "never", "void", "null", "undefined",
                 "JSX", "Element", "ReactNode", "ReactElement", "Iterable", "Date", "RegExp", "Error"}
_FRAMEWORK_TAGS = {"Fragment", "React.Fragment", "Suspense", "React.Suspense", "StrictMode", "React.StrictMode"}

HTML = set("""a abbr address area article aside audio b bdi bdo blockquote body br button canvas caption cite code col
colgroup data datalist dd del details dfn dialog div dl dt em embed fieldset figcaption figure footer form h1 h2 h3 h4
h5 h6 head header hgroup hr html i iframe img input ins kbd label legend li link main map mark menu meta meter nav
noscript object ol optgroup option output p picture pre progress q rp rt ruby s samp section select slot small source
span strong sub summary sup table tbody td template textarea tfoot th thead time title tr track u ul var video wbr svg
path circle rect line polyline polygon g defs use text""".split())
# elements worth naming in a derived purpose
NOTABLE = {"form": "form", "input": "input", "textarea": "textarea", "select": "select", "button": "button",
           "img": "image", "video": "video", "audio": "audio", "canvas": "canvas", "svg": "svg", "table": "table",
           "ul": "list", "ol": "list", "dialog": "dialog", "a": "link", "iframe": "iframe", "details": "details"}


@dataclass
class TypeDecl:
    name: str
    kind: str              # "interface" | "alias"
    span: tuple[int, int]  # inside the braces, or the alias's right side
    extends: list[tuple[int, int]] = field(default_factory=list)
    start: int = 0         # where the declaration starts (for its doc comment)


class Source:
    """One file: its text, the masked text, its type declarations and imports."""

    def __init__(self, path: Path, text: str):
        self.path = path
        self.text = text
        self.m = mask(text)
        self._types: dict[str, TypeDecl] | None = None
        self._imports: dict[str, tuple[str, str]] | None = None

    @property
    def types(self) -> dict[str, TypeDecl]:
        if self._types is None:
            self._types = {}
            dm = depth_map(self.m)
            for mt in _INTERFACE.finditer(self.m):
                if dm[mt.start()] != 0:
                    continue
                o = mt.end() - 1
                ext = []
                if mt.group(3):
                    a = mt.start(3)
                    ext = split_top(self.m, a, a + len(mt.group(3)))
                self._types.setdefault(mt.group(1), TypeDecl(mt.group(1), "interface", (o + 1, match(self.m, o)), ext,
                                                                 mt.start()))
            for mt in _TYPE.finditer(self.m):
                if dm[mt.start()] != 0:
                    continue
                a = mt.end()
                self._types.setdefault(mt.group(1), TypeDecl(mt.group(1), "alias", (a, _type_end(self.m, a)),
                                                                 start=mt.start()))
        return self._types

    @property
    def imports(self) -> dict[str, tuple[str, str]]:
        """local name -> (module specifier, imported name or 'default')."""
        if self._imports is None:
            self._imports = parse_imports(self.m, self.text)
        return self._imports


def parse_imports(m: str, text: str) -> dict[str, tuple[str, str]]:
    out: dict[str, tuple[str, str]] = {}
    for mt in _IMPORT.finditer(m):
        clause = mt.group(1)
        spec = text[mt.start(3):mt.end(3)]
        brace = re.search(r"\{([^}]*)\}", clause)
        if brace:
            for part in brace.group(1).split(","):
                part = part.strip()
                if part.startswith("type "):
                    part = part[5:].strip()
                if not part:
                    continue
                bits = re.split(r"\s+as\s+", part)
                out[bits[-1].strip()] = (spec, bits[0].strip())
        default = re.match(rf"\s*({IDENT})\s*(,|$)", clause)
        if default:
            out[default.group(1)] = (spec, "default")
    return out


def _type_end(m: str, i: int) -> int:
    """End of a type alias's right side: `;` at depth 0, or the next statement."""
    depth = 0
    n = len(m)
    j = i
    while j < n:
        c = m[j]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth < 0:
                return j
        elif depth == 0 and c == ";":
            return j
        elif depth == 0 and c == "\n" and j + 1 < n and (m[j + 1].isalpha() or m[j + 1] in "_$@"):
            return j
        j += 1
    return n


class Project:
    """Shared state across files: parsed sources and a global type-name index."""

    def __init__(self, roots: list[Path], global_types: bool = True):
        self.roots = roots
        self.sources: dict[Path, Source | None] = {}
        self._global: dict[str, list[Path]] | None = None if global_types else {}

    def source(self, path: Path, text: str | None = None) -> Source | None:
        path = path.resolve()
        if path not in self.sources:
            try:
                if text is None:
                    text = path.read_text(encoding="utf-8", errors="replace")
                self.sources[path] = Source(path, text)
            except OSError:
                self.sources[path] = None
        return self.sources[path]

    def resolve_module(self, frm: Path, spec: str) -> Path | None:
        return resolve_module(frm, spec)

    def global_types(self) -> dict[str, list[Path]]:
        if self._global is None:
            from .core import walk
            self._global = {}
            name_re = re.compile(rf"^[ \t]*(?:export\s+)?(?:declare\s+)?(?:interface|type)\s+({IDENT})", re.M)
            for root in self.roots:
                for p in walk(root, (".ts", ".tsx")):
                    try:
                        txt = p.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        continue
                    for mt in name_re.finditer(txt):
                        lst = self._global.setdefault(mt.group(1), [])
                        rp = p.resolve()
                        if rp not in lst:
                            lst.append(rp)
        return self._global


def resolve_module(frm: Path, spec: str) -> Path | None:
    if not spec.startswith("."):
        return None
    base = frm.parent / spec
    if base.suffix in (".js", ".jsx", ".mjs"):  # ESM-style specifiers name the built file
        stem = base.with_suffix("")
        cands = [stem.with_name(stem.name + e) for e in (".ts", ".tsx", ".d.ts")]
        cands = [base] + cands
        for cand in cands:
            if cand.is_file():
                return cand
    cands = [base] + [base.with_name(base.name + e) for e in (".ts", ".tsx", ".d.ts", ".js", ".jsx")]
    cands += [base / f"index{e}" for e in (".ts", ".tsx", ".js", ".jsx")]
    for cand in cands:
        if cand.is_file():
            return cand
    return None


@dataclass
class _Fn:
    name: str
    kind: str
    start: int                       # where the declaration's line starts
    params: tuple[int, int] | None   # inside the parens
    body: tuple[int, int] | None
    type_args: list[tuple[int, int]] = field(default_factory=list)
    exported: str | None = None      # "default" | "named"
    alias_of: str | None = None
    export_name: str | None = None


def is_component_name(name: str) -> bool:
    return bool(re.fullmatch(r"[A-Z][A-Za-z0-9_$]*", name)) and (any(c.islower() for c in name) or len(name) <= 2)


def _parse_init(m: str, i: int) -> dict | None:
    """What an initializer is, if it's a function: kind, params, body, type args."""
    i = skip_ws(m, i)
    if m.startswith("async", i):
        i = skip_ws(m, i + 5)
    if re.match(r"function\b", m[i:i + 9]):
        j = skip_ws(m, i + 8)
        if m[j:j + 1] == "*":
            j = skip_ws(m, j + 1)
        nm = re.match(IDENT, m[j:j + 200])
        if nm:
            j = skip_ws(m, j + nm.end())
        if m[j:j + 1] == "<":
            k = match_angle(m, j)
            if k < 0:
                return None
            j = skip_ws(m, k + 1)
        if m[j:j + 1] != "(":
            return None
        close = match(m, j)
        b = m.find("{", close)
        if b < 0:
            return None
        return {"kind": "function", "params": (j + 1, close), "body": (b, match(m, b) + 1)}
    if m[i:i + 1] == "<":  # generic arrow <T,>(...)
        k = match_angle(m, i)
        if k < 0:
            return None
        i = skip_ws(m, k + 1)
    if m[i:i + 1] == "(":
        close = match(m, i)
        j = skip_ws(m, close + 1)
        if m[j:j + 1] == ":":  # return type
            arrow = m.find("=>", j)
            if arrow < 0 or m[j:arrow].count("{") != m[j:arrow].count("}"):
                return None
            j = arrow
        if not m.startswith("=>", j):
            return None
        return {"kind": "arrow", "params": (i + 1, close), "body": _arrow_body(m, j + 2)}
    nm = re.match(rf"{IDENT}(?:\.{IDENT})*", m[i:i + 200])
    if not nm:
        return None
    callee = nm.group(0)
    j = skip_ws(m, i + nm.end())
    if m.startswith("=>", j) and "." not in callee:
        return {"kind": "arrow", "params": (i, i + nm.end()), "body": _arrow_body(m, j + 2)}
    targs: list[tuple[int, int]] = []
    if m[j:j + 1] == "<":
        k = match_angle(m, j)
        if k < 0:
            return None
        targs = split_top(m, j + 1, k)
        j = skip_ws(m, k + 1)
    if m[j:j + 1] != "(":
        return None
    close = match(m, j)
    args = split_top(m, j + 1, close)
    if not args:
        return None
    short = callee.split(".")[-1]
    inner = _parse_init(m, args[0][0])
    if inner is None:
        ident = m[args[0][0]:args[0][1]].strip()
        if callee in _WRAPPERS and re.fullmatch(IDENT, ident):  # memo(Inner)
            return {"kind": short, "alias": ident, "type_args": targs}
        return None
    inner = dict(inner)
    inner["type_args"] = targs or inner.get("type_args", [])
    if short == "forwardRef":
        inner["kind"] = "forwardRef"
        inner["ref_args"] = bool(targs)
    elif short == "memo" and inner["kind"] != "forwardRef":
        inner["kind"] = "memo"
    return inner


def _arrow_body(m: str, i: int) -> tuple[int, int]:
    i = skip_ws(m, i)
    if m[i:i + 1] in ("(", "{"):
        return (i, match(m, i) + 1)
    return (i, expr_end(m, i))


def _declarations(src: Source) -> tuple[dict[str, _Fn], list[_Fn]]:
    """Every top-level function-like declaration (plus anonymous default
    exports), whatever its export state."""
    m = src.m
    dm = depth_map(m)
    found: dict[str, _Fn] = {}
    anon: list[_Fn] = []

    for mt in _FUNC.finditer(m):
        if dm[mt.start()] != 0:
            continue
        name = mt.group(3)
        exp = "default" if mt.group(2) else ("named" if mt.group(1) else None)
        info = _parse_init(m, m.find("function", mt.start()))
        if not info:
            continue
        fn = _Fn(name or "", "function", mt.start(), info["params"], info["body"], exported=exp)
        if name:
            found.setdefault(name, fn)
        elif exp == "default":
            anon.append(fn)

    for mt in _VAR.finditer(m):
        if dm[mt.start()] != 0:
            continue
        name = mt.group(2)
        if not is_component_name(name):
            continue
        j = mt.end()
        type_ann = None
        if m[j:j + 1] == ":":
            k = j + 1
            depth = 0
            while k < len(m):
                c = m[k]
                if c in "([{<":
                    depth += 1
                elif c in ")]}" or (c == ">" and m[k - 1] != "="):
                    depth -= 1
                elif c == "=" and depth == 0 and m[k + 1:k + 2] != ">":
                    break
                elif c == ";" and depth == 0:
                    k = len(m)
                    break
                k += 1
            if k >= len(m):
                continue
            type_ann = (j + 1, k)
            j = k
        if m[j:j + 1] != "=":
            continue
        info = _parse_init(m, j + 1)
        if not info:
            alias = re.match(rf"\s*({IDENT})\s*(;|\n|$)", m[j + 1:j + 200])
            if not alias or not is_component_name(alias.group(1)):
                continue
            info = {"kind": "alias", "alias": alias.group(1)}  # export const Preview = Grader;
        exp = "named" if mt.group(1) else None
        fn = _Fn(name, info.get("kind", "arrow"), mt.start(), info.get("params"), info.get("body"),
                 list(info.get("type_args", [])), exported=exp, alias_of=info.get("alias"))
        if fn.kind == "forwardRef" and not info.get("ref_args") and fn.type_args:
            fn.type_args = []
        if type_ann and not fn.type_args:
            ann = m[type_ann[0]:type_ann[1]]
            hit = re.search(r"\b(FC|FunctionComponent|VFC|VoidFunctionComponent|ComponentType|"
                            r"ForwardRefExoticComponent|NamedExoticComponent|MemoExoticComponent)\s*<", ann)
            if hit:
                a = type_ann[0] + hit.end() - 1
                fn.type_args = split_top(m, a + 1, match_angle(m, a))
        found.setdefault(name, fn)

    for mt in _CLASS.finditer(m):
        if dm[mt.start()] != 0:
            continue
        if not re.fullmatch(r"(React\.)?(Pure)?Component", mt.group(4)):
            continue
        name = mt.group(3)
        j = mt.end()
        targs: list[tuple[int, int]] = []
        if m[j:j + 1] == "<":
            k = match_angle(m, j)
            if k > 0:
                targs = split_top(m, j + 1, k)
                j = k + 1
        b = m.find("{", j)
        if b < 0:
            continue
        exp = "default" if mt.group(2) else ("named" if mt.group(1) else None)
        fn = _Fn(name or "", "class", mt.start(), None, (b, match(m, b) + 1), targs[:1], exported=exp)
        if name:
            found.setdefault(name, fn)
        elif exp == "default":
            anon.append(fn)

    # export { A, B as C }  (re-exports with `from` are indexed where they live)
    for mt in _EXPORT_LIST.finditer(m):
        if mt.group(2) or dm[mt.start()] != 0:
            continue
        for part in mt.group(1).split(","):
            bits = re.split(r"\s+as\s+", part.strip())
            local = bits[0].strip()
            if local in found:
                public = bits[-1].strip()
                fn = found[local]
                if public == "default":
                    fn.exported = "default"
                else:
                    fn.exported = fn.exported or "named"
                    if public != local:
                        fn.export_name = public

    # export default Foo / memo(Foo) / connect(...)(Foo)
    for mt in _EXPORT_DEFAULT.finditer(m):
        if dm[mt.start()] != 0:
            continue
        end = expr_end(m, mt.end())
        local = [x for x in re.findall(IDENT, m[mt.end():end]) if x in found]
        if local:
            found[local[-1]].exported = "default"
    return found, anon


def has_jsx(m: str, span: tuple[int, int] | None) -> bool:
    if not span:
        return False
    # start a little early: an expression body begins right at its `<`
    return bool(_JSX.search(m, max(0, span[0] - 3), span[1])) or "createElement(" in m[span[0]:span[1]]


def _leading_comment(src: Source, start: int) -> str | None:
    """The comment right above a declaration (JSDoc or // lines), cleaned."""
    t = src.text
    j = start
    while j > 0 and t[j - 1] in " \t\n\r":
        j -= 1
    if t[j:start].count("\n") > 1:  # a blank line between: not this declaration's
        return None
    if t[:j].endswith("*/"):
        a = t.rfind("/*", 0, j)
        return _clean_comment(t[a:j]) if a >= 0 else None
    lines = []
    k = j
    while k > 0:
        ls = t.rfind("\n", 0, k) + 1
        line = t[ls:k].strip()
        if not line.startswith("//"):
            break
        lines.append(line[2:].strip())
        k = ls - 1
    if lines:
        return _clean_comment("\n".join(reversed(lines)), slashes=True)
    return None


def _clean_comment(raw: str, slashes: bool = False) -> str | None:
    body = raw
    if not slashes:
        body = re.sub(r"^/\*+!?", "", body)
        body = re.sub(r"\*+/$", "", body)
    out = []
    for line in body.splitlines():
        line = re.sub(r"^\s*\*+ ?", "", line).strip()
        if line.startswith("@"):
            tag = re.match(r"@(\w+)\s*(.*)", line)
            if tag and tag.group(1) in ("description", "summary") and tag.group(2):
                out.append(tag.group(2))
            if out:
                break
            continue
        out.append(line)
    text = " ".join(x for x in out if x).strip()
    if not text or _NOISE_COMMENT.match(text) or re.fullmatch(r"[-=*#/\s~_]+", text):
        return None
    return text


def first_sentence(text: str, limit: int = 120) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    m = re.search(r"(?<=[A-Za-z0-9)\]`'\"])[.!?](?=\s|$)", text)
    if m:
        text = text[: m.end()]
    if len(text) > limit:
        cut = text[:limit].rsplit(" ", 1)[0]
        text = cut.rstrip(",;:-— (") + "…"
    return text


def _file_comment(src: Source) -> str | None:
    """A detached doc block above the first declaration: the file's purpose."""
    first_decl = re.search(r"^[ \t]*(export\s+)?(default\s+)?(function|const|class|let|var|interface|type)\b",
                           src.m, re.M)
    limit = first_decl.start() if first_decl else len(src.text)
    for mt in re.finditer(r"/\*\*(?:.|\n)*?\*/", src.text[:limit]):
        if not re.match(r"[ \t]*\r?\n[ \t]*\r?\n", src.text[mt.end():mt.end() + 8]):
            continue  # attached to whatever follows
        c = _clean_comment(mt.group(0))
        if c:
            return c
    return None


def split_name(name: str) -> list[str]:
    """MessageItem -> Message, Item; DMKeyLink -> DM, Key, Link; I18nProvider -> I18n, Provider."""
    parts = re.split(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|[_$]+", name)
    return [p for p in parts if p]


def humanize(name: str) -> str:
    words = split_name(name) or [name]
    out = [words[0]] + [w if (w.isupper() and len(w) > 1) else w.lower() for w in words[1:]]
    return " ".join(out)


def _tags(m: str, span: tuple[int, int] | None, self_name: str) -> tuple[list[str], list[str]]:
    comps: list[str] = []
    elems: list[str] = []
    if not span:
        return comps, elems
    for t in _TAG.findall(m, span[0], span[1]):
        if t[0].isupper():
            if t in _FRAMEWORK_TAGS or t == self_name or t.endswith((".Provider", ".Consumer")):
                continue
            if t not in comps:
                comps.append(t)
        elif t in HTML and t not in elems:
            elems.append(t)
    return comps, elems


# What a generic name is for, when nothing says so in a comment. Matched on the
# name's last words (lowercase); first match wins, so longer patterns go first.
_SHAPES: list[tuple[tuple[str, ...], str]] = [
    (("list", "detail", "view"), "a list on the left, the selected item's detail on the right"),
    (("list", "detail"), "a list on the left, the selected item's detail on the right"),
    (("master", "detail"), "a list on the left, the selected item's detail on the right"),
    (("split", "view"), "two panes side by side"),
    (("scroll", "list", "view"), "a scrolling list of items"),
    (("scroll", "list"), "a scrolling list of items"),
    (("virtual", "list"), "a long scrolling list that only renders what's visible"),
    (("tabbed", "view"), "a tab bar and the selected tab's content"),
    (("tab", "view"), "a tab bar and the selected tab's content"),
    (("tabs",), "a tab bar and the selected tab's content"),
    (("side", "panel"), "panel chrome for the side column"),
    (("side", "bar"), "a sidebar"),
    (("sidebar",), "a sidebar"),
    (("bottom", "sheet"), "a sheet that slides up from the bottom"),
    (("sheet",), "a sheet over the page"),
    (("drawer",), "a drawer that slides in from the edge"),
    (("confirm", "dialog"), "asks the user to confirm or cancel"),
    (("confirm", "modal"), "asks the user to confirm or cancel"),
    (("modal",), "a modal dialog over the page"),
    (("dialog",), "a dialog over the page"),
    (("popover",), "a popover anchored to an element"),
    (("tooltip",), "a tooltip"),
    (("dropdown",), "a dropdown menu"),
    (("context", "menu"), "a right-click menu"),
    (("menu",), "a menu of actions"),
    (("toolbar",), "a row of actions"),
    (("empty", "state"), "the message shown when there's nothing to show"),
    (("spinner",), "a loading indicator"),
    (("skeleton",), "a placeholder while content loads"),
    (("layout",), "page layout around your content"),
    (("picker",), "pick {what} from a list"),
    (("selector",), "pick {what}"),
    (("badge",), "a small badge{for}"),
    (("avatar",), "a user's picture{for}"),
    (("card",), "a card{for}"),
    (("panel",), "a panel{for}"),
    (("list",), "a list{of}"),
]
# prop names that say what a component offers, in a stable order
_FEATURES: list[tuple[tuple[str, ...], str]] = [
    (("title", "heading", "header"), "title"),
    (("onClose", "onDismiss"), "close button"),
    (("searchPlaceholder", "getSearchText", "onSearch", "query", "filterText"), "search box"),
    (("onCreate", "onAdd", "onNew"), "create button"),
    (("onBack",), "back button"),
    (("loading", "isLoading"), "loading state"),
    (("emptyMessage", "emptyListMessage", "emptyText", "emptyState", "renderEmpty"), "empty state"),
    (("onLoadMore", "hasMore", "loadMore"), "load more"),
    (("children",), "your content inside"),
]


def _shape(words: list[str]) -> str | None:
    low = [w.lower() for w in words]
    for pat, phrase in _SHAPES:
        n = len(pat)
        if len(low) >= n and tuple(low[-n:]) == pat:
            rest = " ".join(low[:-n])
            if "{what}" in phrase:
                art = "an" if rest[:1] in "aeiou" else "a"
                return phrase.replace("{what}", f"{art} {rest}" if rest else "an item")
            if "{for}" in phrase or "{of}" in phrase:
                if rest:
                    return None  # "a panel for events" only says the name again
                return phrase.replace("{for}", "").replace("{of}", "")
            return phrase
    return None


def derive_purpose(name: str, uses: list[str], elements: list[str], props: list[Prop] | None = None) -> str:
    """A deterministic purpose: what a generic name is for (ListDetailView: a list
    on the left, the selected item's detail on the right), with what the props
    offer; else the name, the components it renders and its notable elements."""
    names = {p.name for p in props or []}
    feats = [word for keys, word in _FEATURES if names & set(keys)]
    words = split_name(name) or [name]
    shape = _shape(words)
    if shape:
        text = f"{humanize(name)}: {shape}"
        if feats:
            text += "; has " + ", ".join(feats)
        return text
    text = humanize(name)
    if uses:
        text += ": " + ", ".join(uses[:4]) + (f" +{len(uses) - 4}" if len(uses) > 4 else "")
    notable: list[str] = []
    for e in elements:
        word = NOTABLE.get(e)
        if word and word not in notable:
            notable.append(word)
    if notable:
        text += (" with " if not uses else "; ") + ", ".join(notable[:4])
    return text


def _props_doc(reader: "_PropsReader", src: Source, props_type: str) -> str | None:
    """The doc comment on the props interface or type (`FooProps`), if it has one."""
    m = re.match(rf"({IDENT})(?:<.*>)?$", props_type.strip())
    if not m or m.group(1) in BUILTIN_TYPES:
        return None
    decl_src, decl = reader.lookup(src, m.group(1))
    if decl is None or decl_src is None:
        return None
    return _leading_comment(decl_src, decl.start)


# ---- props -----------------------------------------------------------------

class _PropsReader:
    def __init__(self, project: Project):
        self.project = project
        self.extends: list[str] = []
        self.resolved = True

    def from_type(self, src: Source, a: int, b: int, depth: int = 0, optional_all: bool = False) -> list[Prop]:
        """Props from the type expression src.text[a:b]."""
        m = src.m
        if depth > 5:
            return []
        props: list[Prop] = []
        union = len(split_top(m, a, b, "|")) > 1
        for pa, pb in split_top(m, a, b, "&|"):
            pa = skip_ws(m, pa)
            seg = m[pa:pb].strip()
            if not seg:
                continue
            if seg.startswith("{"):
                props += self.members(src, pa + 1, match(m, pa), optional_all or union)
                continue
            gm = re.match(rf"({IDENT}(?:\.{IDENT})*)\s*(<)?", seg)
            if not gm:
                continue
            tname = gm.group(1)
            short = tname.split(".")[-1]
            targs: list[tuple[int, int]] = []
            if gm.group(2):
                lt = pa + seg.index("<")
                close = match_angle(m, lt)
                if close > 0:
                    targs = split_top(m, lt + 1, close)
            if tname in _PASS_TYPES and targs:
                got = self.from_type(src, *targs[0], depth + 1, optional_all or short == "Partial")
                if short == "PropsWithChildren" and not any(p.name == "children" for p in got):
                    got.append(Prop("children", True, "ReactNode"))
                props += got
                continue
            if short in ("Omit", "Pick") and len(targs) == 2:
                keys = set(re.findall(r"['\"]([^'\"]+)['\"]", src.text[targs[1][0]:targs[1][1]]))
                got = self.from_type(src, *targs[0], depth + 1, optional_all)
                props += [p for p in got if (p.name in keys) == (short == "Pick")]
                continue
            if tname in BUILTIN_TYPES or tname.split(".")[0] in ("JSX",):
                continue
            if _DOM_TYPE.search(tname) or tname.startswith("React."):
                self.extends.append(_compact(src.text[pa:pb]))
                continue
            got = self.named(src, tname, depth)
            if got is None:
                self.extends.append(_compact(src.text[pa:pb]))
                self.resolved = False
                continue
            if optional_all or union:
                got = [Prop(p.name, True, p.type) for p in got]
            props += got
        return _dedupe(props)

    def named(self, src: Source, name: str, depth: int) -> list[Prop] | None:
        decl_src, decl = self.lookup(src, name)
        if decl is None or decl_src is None:
            return None
        if decl.kind == "interface":
            props: list[Prop] = []
            for ea, eb in decl.extends:
                props += self.from_type(decl_src, ea, eb, depth + 1)
            props += self.members(decl_src, *decl.span)
            return _dedupe(props)
        return self.from_type(decl_src, *decl.span, depth + 1)

    def lookup(self, src: Source, name: str) -> tuple[Source | None, TypeDecl | None]:
        if name in src.types:
            return src, src.types[name]
        imp = src.imports.get(name)
        if imp:
            path = self.project.resolve_module(src.path, imp[0])
            if path:
                other = self.project.source(path)
                if other and imp[1] in other.types:
                    return other, other.types[imp[1]]
        cands = self.project.global_types().get(name, [])
        if len(cands) == 1:
            other = self.project.source(cands[0])
            if other and name in other.types:
                return other, other.types[name]
        return None, None

    def members(self, src: Source, a: int, b: int, optional_all: bool = False) -> list[Prop]:
        t = src.text
        out: list[Prop] = []
        for sa, sb in _member_spans(src.m, a, b):
            sa = skip_ws(src.m, sa)  # past comments (blank in the masked text)
            mm = _MEMBER.match(t[sa:sb])
            if not mm:
                continue
            ty = _compact(t[sa + mm.end():sb]) if mm.group(4) == ":" else "function"
            out.append(Prop(mm.group(2), bool(mm.group(3)) or optional_all, ty or None))
        return out


def _member_spans(m: str, a: int, b: int) -> list[tuple[int, int]]:
    spans = []
    for sa, sb in split_top(m, a, b, ";,"):
        cur = sa
        k = m.find("\n", sa, sb)
        while k >= 0:
            if _MEMBER.match(m[k + 1:sb]) and m[cur:k].strip() and _balanced(m, cur, k):
                spans.append((cur, k))
                cur = k + 1
            k = m.find("\n", k + 1, sb)
        spans.append((cur, sb))
    return [(x, y) for x, y in spans if m[x:y].strip()]


def _balanced(m: str, a: int, b: int) -> bool:
    d = 0
    for c in m[a:b]:
        if c in "([{":
            d += 1
        elif c in ")]}":
            d -= 1
    return d <= 0


def _compact(s: str, limit: int = 60) -> str:
    s = re.sub(r"\s+", " ", s).strip().rstrip(";,").strip()
    s = re.sub(r"^\|\s*", "", s)
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def _dedupe(props: list[Prop]) -> list[Prop]:
    seen: dict[str, Prop] = {}
    for p in props:
        seen.pop(p.name, None)
        seen[p.name] = p
    return list(seen.values())


def _param(src: Source, a: int, b: int) -> tuple[list[Prop], tuple[int, int] | None, str | None]:
    """A component's first parameter: destructured names (a default makes one
    optional), the span of its type annotation, and its name if not destructured."""
    m, t = src.m, src.text
    a = skip_ws(m, a)
    names: list[Prop] = []
    ident = None
    if m[a:a + 1] == "{":
        close = match(m, a)
        for sa, sb in split_top(m, a + 1, close):
            entry = t[sa:sb].strip()
            if entry.startswith("..."):
                continue
            nm = re.match(rf"['\"]?({IDENT})", entry)
            if nm:
                names.append(Prop(nm.group(1), bool(re.search(r"=(?!>)", m[sa:sb])), None))
        j = skip_ws(m, close + 1)
    else:
        nm = re.match(IDENT, m[a:b])
        if not nm:
            return names, None, None
        ident = nm.group(0)
        j = skip_ws(m, a + nm.end())
        if m[j:j + 1] == "?":
            j += 1
    ann = None
    if m[j:j + 1] == ":":
        parts = split_top(m, j + 1, b, "=")
        ann = (j + 1, parts[0][1] if parts else b)
    return names, ann, ident


def _props_destructured_in_body(src: Source, ident: str, body: tuple[int, int] | None, reader: "_PropsReader"
                                ) -> list[Prop]:
    """`const { a, b = 1 } = props` (optionally `as SomeType`) inside the body."""
    if not body:
        return []
    m = src.m
    for mt in re.finditer(r"\b(?:const|let|var)\s*\{", m[body[0]:body[1]]):
        o = body[0] + mt.end() - 1
        close = match(m, o)
        after = re.match(rf"\s*=\s*{re.escape(ident)}\b(\s+as\s+(?:unknown\s+as\s+)?)?", m[close + 1:close + 200])
        if not after:
            continue
        names, _, _ = _param(src, o, close + 1)
        if after.group(1):
            ta = close + 1 + after.end()
            typed = reader.from_type(src, ta, expr_end(m, ta))
            if typed and reader.resolved:
                have = {p.name for p in names}
                defaults = {p.name for p in names if p.optional}
                return [Prop(p.name, p.optional or p.name in defaults, p.type) for p in typed if p.name in have] + \
                    [p for p in names if p.name not in {t.name for t in typed}]
        return names
    return []


def _props_usage(src: Source, ident: str, body: tuple[int, int] | None) -> list[Prop]:
    if not body:
        return []
    found: list[str] = []
    for nm in re.findall(rf"\b{re.escape(ident)}\.({IDENT})", src.m[body[0]:body[1]]):
        if nm not in found:
            found.append(nm)
    return [Prop(n, False, None) for n in found]


def _default_name(path: Path) -> str:
    stem = path.name.split(".")[0]
    if stem == "index":
        stem = path.parent.name
    return "".join(w[:1].upper() + w[1:] for w in re.split(r"[-_\s]+", stem) if w)


def scan_file(project: Project, path: Path, rel: str, text: str | None = None) -> list[Component]:
    src = project.source(path, text)
    if src is None:
        return []
    decls, anon = _declarations(src)
    default_name = _default_name(path)
    for fn in anon:
        fn.name = default_name
    file_comment: str | None = None
    file_comment_read = False
    comps: list[Component] = []
    # exported components, and the ones defined in the file without an export
    # (a Stat helper inside a page): marked local, they can't be imported as they
    # stand, but a new component that copies one is still a copy
    for fn in [f for f in list(decls.values()) + anon if f.exported or is_component_name(f.name)]:
        public = fn.export_name or fn.name
        if not is_component_name(public):
            continue
        target = fn
        if fn.alias_of:
            inner = decls.get(fn.alias_of)
            if inner is None or inner.alias_of:
                continue
            target = inner
        if not has_jsx(src.m, target.body):
            continue
        reader = _PropsReader(project)
        props: list[Prop] = []
        props_type = None
        if target.kind == "class":
            if target.type_args:
                ta = target.type_args[0]
                props_type = _compact(src.text[ta[0]:ta[1]])
                props = reader.from_type(src, *ta)
            if not props:
                props = _props_usage(src, "this.props", target.body)
        else:
            names: list[Prop] = []
            ann = ident = None
            if target.params and src.m[target.params[0]:target.params[1]].strip():
                first = split_top(src.m, *target.params)
                if first:
                    names, ann, ident = _param(src, *first[0])
            ta = ann
            if ta is None:
                targs = fn.type_args or target.type_args
                if targs:
                    ta = targs[1] if fn.kind == "forwardRef" and len(targs) > 1 else targs[0]
            if ta:
                props_type = _compact(src.text[ta[0]:ta[1]])
                props = reader.from_type(src, *ta)
            if names:
                have = {p.name for p in props}
                defaults = {p.name for p in names if p.optional}
                props = [Prop(p.name, p.optional or p.name in defaults, p.type) for p in props]
                if not props or not reader.resolved:
                    props += [p for p in names if p.name not in have]
            elif ident and not props:
                props = _props_destructured_in_body(src, ident, target.body, reader) or \
                    _props_usage(src, ident, target.body)
        uses, elements = _tags(src.m, target.body, fn.name)
        purpose = _leading_comment(src, fn.start)
        if purpose is None and target is not fn:
            purpose = _leading_comment(src, target.start)
        source = "comment"
        if purpose is None and props_type:
            purpose = _props_doc(reader, src, props_type)
            source = "props-doc"
        if purpose is None and public == default_name:
            if not file_comment_read:
                file_comment = _file_comment(src)
                file_comment_read = True
            purpose = file_comment
            source = "file"
        if purpose:
            purpose = first_sentence(purpose)
        else:
            purpose = derive_purpose(public, uses, elements, props)
            source = "derived"
        comp = Component(
            name=public, path=rel, export=fn.exported or "local", props=props, props_type=props_type,
            extends=reader.extends, purpose=purpose, purpose_source=source, uses=uses, elements=elements,
            kind=target.kind if fn.kind == "alias" else fn.kind, line=src.text.count("\n", 0, fn.start) + 1,
        )
        comp._body = (src, target.body)
        comps.append(comp)
    return comps
