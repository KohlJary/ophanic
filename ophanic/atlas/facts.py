"""Per-file facts for the atlas: what one JS/TS file declares and does.

Everything here is read from one file with the library's masking lexer
(jsscan), so it's cheap and cacheable: the atlas keeps these facts per file,
keyed by mtime and size, and `atlas --update` re-reads only what changed.
Linking files to each other (imports, calls, URLs, routes) happens later, in
link.py, from these facts alone.

A file's facts are plain JSON:

    functions   every function-like thing at any depth: declarations, arrows
                assigned to a const, object and class methods, and the inline
                handlers in JSX (`onClick={() => send()}`), each with its
                params, local consts, calls (callee text + argument text) and,
                for components, the JSX it renders
    imports     local name -> [module specifier, imported name] ('*' for a namespace)
    exports     public name -> local name; reexports
    consts      module-level `const X = <expr>` (for evaluating URLs)
    routes      `fastify.post('/x', handler)` and friends
    registers   `app.register(plugin, { prefix })`, `addHook`, `decorate`
    registries  `registerView({ id, label, View })` and friends
    plugin      `definePlugin({ id })` / a manifest's id
    strings     string-literal tokens (to tell whether a CSS class is used)
    schema      tables, their columns and keys, and columns compared in queries (schema.py)
"""
from __future__ import annotations

import bisect
import re

from ..library.jsscan import depth_map, expr_end, mask, match, match_angle, skip_ws, split_top
from ..library.react import IDENT, _parse_init, parse_imports
from .schema import extract_schema

FACTS_VERSION = 13
_I18N = re.compile(r"""\s*(?:i18n\.)?t\(\s*['"]([\w.:-]+)['"]\s*[,)]""")

KEYWORDS = {"if", "for", "while", "switch", "catch", "function", "return", "typeof", "new", "await",
            "yield", "delete", "void", "in", "of", "do", "else", "try", "finally", "with", "case",
            "super", "import", "export", "class", "const", "let", "var", "throw", "instanceof", "async"}
_CALL = re.compile(r"(?<![\w$.])((?:[A-Za-z_$][\w$]*)(?:\s*\??\.\s*[A-Za-z_$][\w$]*)*)\s*(?:\?\.)?\s*(?=[(<`])")
_FUNC_DECL = re.compile(rf"(?<![\w$.])(?:async\s+)?function\b\s*\*?\s*({IDENT})?\s*(?=[(<])")
_VAR = re.compile(rf"(?<![\w$.])(?:const|let|var)\s+({IDENT})\s*(?::[^=;]{{0,200}}?)?=(?![=>])")
_DESTRUCT = re.compile(r"(?<![\w$.])(?:const|let|var)\s+\{([^{}]*)\}\s*(?::[^=;]{0,200}?)?=(?!=)")
_METHOD = re.compile(rf"^[ \t]*((?:(?:public|private|protected|static|async|readonly|override|get|set)\s+)*)"
                     rf"({IDENT})\s*(?:<[^>()]*>)?\s*\(", re.M)
_PROP_FN = re.compile(rf"(?<![\w$.?])({IDENT})\s*:\s*(?=async\b|function\b|\(|{IDENT}\s*=>)")
_NS_IMPORT = re.compile(r"^[ \t]*import\s+(?:([A-Za-z_$][\w$]*)\s*,\s*)?\*\s+as\s+([A-Za-z_$][\w$]*)\s+from\s+(['\"])([^'\"]+)\3", re.M)
_DYN_IMPORT = re.compile(r"(?:const|let|var)\s*\{([^}]*)\}\s*=\s*(?:await\s+)?import\(\s*(['\"])([^'\"]+)\2\s*\)")
_DYN_IMPORT1 = re.compile(r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:await\s+)?import\(\s*(['\"])([^'\"]+)\2\s*\)")
_LAZY = re.compile(r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:React\.)?lazy\(\s*(?:async\s*)?\(\)\s*=>\s*import\(\s*(['\"])([^'\"]+)\2")
_ANY_DYN = re.compile(r"(?<![\w$.])import\(\s*(['\"])([^'\"]+)\1\s*\)")
_REQUIRE = re.compile(r"(?:const|let|var)\s+(?:\{([^}]*)\}|([A-Za-z_$][\w$]*))\s*=\s*require\(\s*(['\"])([^'\"]+)\3\s*\)")
_SIDE_IMPORT = re.compile(r"^[ \t]*import\s+(['\"])([^'\"]+)\1", re.M)
_EXPORT_DECL = re.compile(rf"^[ \t]*export\s+(default\s+)?(?:declare\s+)?(?:async\s+)?(function\s*\*?|const|let|var|class|abstract\s+class|enum|interface|type)\s+({IDENT})", re.M)
_EXPORT_LIST = re.compile(r"^[ \t]*export\s+(type\s+)?\{([^}]*)\}\s*(?:from\s*(['\"])([^'\"]+)\3)?", re.M)
_EXPORT_STAR = re.compile(r"^[ \t]*export\s+\*\s+(?:as\s+([A-Za-z_$][\w$]*)\s+)?from\s*(['\"])([^'\"]+)\2", re.M)
_EXPORT_DEFAULT = re.compile(r"^[ \t]*export\s+default\s+(?!function\b|class\b|async\b|abstract\b)", re.M)
_TYPE_DECL = re.compile(rf"^[ \t]*(?:export\s+)?(?:declare\s+)?(interface\s+{IDENT}[^{{]*\{{|type\s+{IDENT}\s*(?:<[^=]*?>)?\s*=)", re.M)
_JSX_START = re.compile(r"(?:^|[(\[{,:?=>]|&&|\|\||\breturn)\s*(<)(?:[A-Za-z][\w.:-]*[\s/>]|>)", re.M)
_TYPE_LIKE = re.compile(r"(\s*(readonly\s+)?[A-Za-z_$][\w$]*\??\s*:(?:[^;={}]|=>)*(\{[^{}]*\})?(?:[^;={}]|=>)*[;,]?)*\s*")
_AUTH = re.compile(r"!\s*(?:request|req|ctx)\.(?:actor|user|session|auth)\b|\b(?:requireAuth|ensureAuth|authenticate|requireUser|isAuthenticated)\b|\b401\b")
_INLINE_HOST = re.compile(r"(?<![\w$])([A-Za-z_$][\w$]*)\s*\.\s*(get|post|put|patch|delete|head|options|all|register|addHook|decorate|use|route)\s*(?:<[^()]*>)?\s*\(")
_WS_ON = re.compile(r"\.type\s*===?\s*(['\"])([^'\"\n]+)\1|\bcase\s+(['\"])([^'\"\n]+)\3\s*:")
EVENT_SHAPE = re.compile(r"^[a-z][\w-]*(?:[:.][\w-]+)+$")
_STR_TOKENS = re.compile(r"[A-Za-z_][\w-]*")
_ROUTE = re.compile(r"(?<![\w$])([A-Za-z_$][\w$]*)\s*\.\s*(get|post|put|patch|delete|head|options|all|route)\s*(?=[(<])")
HTML_KEEP = re.compile(r"^(on[A-Z]\w*|href|to|type|aria-label|title|role|action|className|id|name)$")
ARG_CAP = 700
MAX_ARGS = 5


class _Lines:
    def __init__(self, text: str):
        self.starts = [0] + [i + 1 for i, c in enumerate(text) if c == "\n"]

    def __call__(self, pos: int) -> int:
        return bisect.bisect_right(self.starts, pos)


def _strip(s: str, cap: int = ARG_CAP) -> str:
    s = " ".join(s.split())
    return s if len(s) <= cap else s[:cap]


def _param_names(text: str, m: str, a: int, b: int) -> tuple[list[str], dict[str, str], list[str]]:
    """Positional param names, defaults, and the destructured names of the first param."""
    names: list[str] = []
    defaults: dict[str, str] = {}
    destructured: list[str] = []
    for i, (x, y) in enumerate(split_top(m, a, b)):
        seg = m[x:y].strip()
        raw = text[x:y].strip()
        if seg.startswith("{"):
            o = m.index("{", x)
            close = match(m, o)
            ds = []
            for p in split_top(m, o + 1, close):
                nm = re.match(rf"\s*(?:\.\.\.)?({IDENT})", m[p[0]:p[1]])
                if nm:
                    ds.append(nm.group(1))
            if i == 0:
                destructured = ds
            names.append("{" + ",".join(ds) + "}")
            continue
        nm = re.match(rf"(?:\.\.\.)?({IDENT})", seg)
        if not nm:
            names.append("_")
            continue
        names.append(nm.group(1))
        eq = re.search(r"(?<![=!<>])=(?![>=])", seg)
        if eq and "=" in raw:
            defaults[nm.group(1)] = _strip(raw[raw.index("=") + 1:], 200)
    return names, defaults, destructured


def _type_spans(m: str) -> list[tuple[int, int]]:
    out = []
    for mt in _TYPE_DECL.finditer(m):
        if mt.group(1).startswith("interface"):
            out.append((mt.start(), match(m, mt.end() - 1)))
        else:
            out.append((mt.start(), expr_end(m, mt.end())))
    return out


def _inside(spans: list[tuple[int, int]], pos: int) -> bool:
    return any(a <= pos <= b for a, b in spans)


def obj_keys(m: str, a: int, b: int) -> dict[str, tuple[int, int]]:
    """Top-level keys of an object literal whose braces are at a and b."""
    out: dict[str, tuple[int, int]] = {}
    for x, y in split_top(m, a + 1, b):
        seg = m[x:y]
        km = re.match(rf"\s*(['\"]?)({IDENT})\1\s*:", seg)
        if km:
            out[km.group(2)] = (x + km.end(), y)
            continue
        mm = re.match(rf"\s*(?:async\s+)?({IDENT})\s*\(", seg)
        if mm:
            out[mm.group(1)] = (x, y)
            continue
        sh = re.match(rf"\s*({IDENT})\s*$", seg)
        if sh:
            out[sh.group(1)] = (x, y)
    return out


def _literal(text: str, a: int, b: int) -> str | None:
    s = text[a:b].strip()
    mt = re.fullmatch(r"(['\"`])([^'\"`$]*)\1", s)
    return mt.group(2) if mt else None


def _match_table(m: str) -> dict[int, int]:
    """Opening bracket index -> its closing index, in one pass."""
    tab: dict[int, int] = {}
    stack: list[int] = []
    for i, c in enumerate(m):
        if c in "([{":
            stack.append(i)
        elif c in ")]}" and stack:
            tab[stack.pop()] = i
    for i in stack:
        tab[i] = len(m) - 1
    return tab


def extract(rel: str, text: str) -> dict:
    """The facts of one JS/TS file."""
    m = mask(text)
    tab = _match_table(m)

    def match(_m, i):  # noqa: F811  O(1) with the table
        return tab.get(i, len(m) - 1)

    def split_top(_m, start, end, seps=","):  # noqa: F811
        spans = []
        a = start
        j = start
        angle = 0
        while j < end:
            c = m[j]
            if c in "([{":
                j = tab.get(j, end) + 1
                continue
            if c == "<":
                angle += 1
            elif c == ">" and m[j - 1] != "=" and angle:
                angle -= 1
            elif c in seps and angle == 0:
                spans.append((a, j))
                a = j + 1
            j += 1
        spans.append((a, end))
        return [(x, y) for x, y in spans if m[x:y].strip()]
    dm = depth_map(m)
    line = _Lines(text)
    tspans = _type_spans(m)
    facts: dict = {"v": FACTS_VERSION, "rel": rel, "imports": {}, "exports": {}, "reexports": [],
                   "consts": {}, "functions": [], "routes": [], "registers": [], "registries": [],
                   "plugin": None, "strings": [], "ws_file": False, "jsx": False, "side_imports": [],
                   "dyn_imports": []}

    # ---- imports and exports ----------------------------------------------------
    imports = {k: list(v) for k, v in parse_imports(m, text).items()}
    for mt in _NS_IMPORT.finditer(m):
        spec = text[mt.start(4):mt.end(4)]
        imports[mt.group(2)] = [spec, "*"]
        if mt.group(1):
            imports[mt.group(1)] = [spec, "default"]
    for mt in _DYN_IMPORT.finditer(m):
        spec = text[mt.start(3):mt.end(3)]
        for part in mt.group(1).split(","):
            bits = [b.strip() for b in re.split(r"\s*:\s*", part.strip()) if b.strip()]
            if bits:
                imports[bits[-1]] = [spec, bits[0]]
    for mt in _REQUIRE.finditer(m):
        spec = text[mt.start(4):mt.end(4)]
        if mt.group(2):
            imports[mt.group(2)] = [spec, "*"]
        for part in (mt.group(1) or "").split(","):
            bits = [b.strip() for b in re.split(r"\s*:\s*", part.strip()) if b.strip()]
            if bits:
                imports[bits[-1]] = [spec, bits[0]]
    for rx, what in ((_DYN_IMPORT1, "*"), (_LAZY, "default")):
        for mt in rx.finditer(m):
            imports.setdefault(mt.group(1), [text[mt.start(3):mt.end(3)], what])
    facts["imports"] = imports
    facts["side_imports"] = [text[mt.start(2):mt.end(2)] for mt in _SIDE_IMPORT.finditer(m)]
    facts["dyn_imports"] = sorted({text[mt.start(2):mt.end(2)] for mt in _ANY_DYN.finditer(m)})
    exports: dict[str, str] = {}
    types: list[str] = []
    for mt in _EXPORT_DECL.finditer(m):
        if dm[mt.start()] != 0:
            continue
        if mt.group(2) in ("interface", "type"):
            types.append(mt.group(3))
            continue
        exports["default" if mt.group(1) else mt.group(3)] = mt.group(3)
    for mt in _EXPORT_LIST.finditer(m):
        if dm[mt.start()] != 0:
            continue
        spec = text[mt.start(4):mt.end(4)] if mt.group(4) is not None else None
        for part in mt.group(2).split(","):
            bits = [b.strip() for b in re.split(r"\s+as\s+", part.strip().removeprefix("type ")) if b.strip()]
            if not bits:
                continue
            if spec:
                facts["reexports"].append([spec, bits[0], bits[-1]])
            elif not mt.group(1):
                exports[bits[-1]] = bits[0]
    for mt in _EXPORT_STAR.finditer(m):
        facts["reexports"].append([text[mt.start(3):mt.end(3)], "*", mt.group(1) or "*"])
    for mt in _EXPORT_DEFAULT.finditer(m):
        if dm[mt.start()] != 0:
            continue
        end = expr_end(m, mt.end())
        seg = m[mt.end():end]
        idm = re.fullmatch(rf"\s*({IDENT})\s*;?\s*", seg)
        if idm:
            exports["default"] = idm.group(1)
        else:
            exports["default"] = "@default"
            inner = [x for x in re.findall(IDENT, seg)]
            facts["default_refs"] = inner[:20]
    facts["exports"] = exports
    facts["types"] = types

    # ---- functions ----------------------------------------------------------------
    fns: list[dict] = []
    name_pos: set[int] = set()
    seen_spans: set[tuple[int, int]] = set()

    def add_fn(name: str, kind: str, start: int, params, body, name_at: int | None = None) -> dict | None:
        if body is None or body[1] <= body[0]:
            return None
        key = (body[0], body[1])
        if key in seen_spans:
            return None
        seen_spans.add(key)
        names, defaults, destr = _param_names(text, m, *params) if params else ([], {}, [])
        f = {"name": name, "kind": kind, "line": line(start), "span": [body[0], body[1]], "start": start,
             "params": names, "defaults": defaults, "props": destr, "top": dm[start] == 0}
        fns.append(f)
        if name_at is not None:
            name_pos.add(name_at)
        return f

    for mt in _FUNC_DECL.finditer(m):
        if _inside(tspans, mt.start()):
            continue
        info = _parse_init(m, m.find("function", mt.start()))
        if info:
            add_fn(mt.group(1) or "function", "function", mt.start(), info["params"], info["body"],
                   mt.start(1) if mt.group(1) else None)
    for mt in _VAR.finditer(m):
        if _inside(tspans, mt.start()):
            continue
        info = _parse_init(m, mt.end())
        if info and info.get("body"):
            add_fn(mt.group(1), info.get("kind", "arrow"), mt.start(), info.get("params"), info["body"])
    for mt in _METHOD.finditer(m):
        name = mt.group(2)
        if name in KEYWORDS or _inside(tspans, mt.start()) or dm[mt.start(2)] == 0:
            continue
        o = m.index("(", mt.start(2))
        close = match(m, o)
        j = skip_ws(m, close + 1)
        if m[j:j + 1] == ":":
            k = m.find("{", j)
            if k < 0 or "=>" in m[j:k] or ";" in m[j:k] or "\n" in m[j:k].strip():
                continue
            j = k
        if m[j:j + 1] != "{":
            continue
        add_fn(name, "method", mt.start(2), (o + 1, close), (j, match(m, j) + 1), mt.start(2))
    for mt in _PROP_FN.finditer(m):
        if _inside(tspans, mt.start()) or mt.group(1) in KEYWORDS:
            continue
        info = _parse_init(m, mt.end())
        if not info or not info.get("body"):
            continue
        b0, b1 = info["body"]
        if m[b0:b0 + 1] != "{" and "(" not in m[b0:b1]:
            continue  # `onClick: () => void` in a type
        if m[b0:b0 + 1] == "{" and _TYPE_LIKE.fullmatch(m[b0 + 1:b1 - 1]):
            continue  # `status: (n: number) => { send: (b: unknown) => unknown }` in a type
        add_fn(mt.group(1), "property", skip_ws(m, mt.end()), info.get("params"), info["body"])

    # inline functions handed to routes, register, hooks and decorate: their own functions
    for mt in _INLINE_HOST.finditer(m):
        o_open = m.find("(", mt.end() - 1)
        if o_open < 0:
            continue
        close = match(m, o_open)
        for x, y in split_top(m, o_open + 1, close):
            a0 = skip_ws(m, x)
            info = _parse_init(m, a0)
            if info and info.get("body") and info["body"][1] <= y + 1 and info.get("kind") in ("arrow", "function"):
                add_fn(mt.group(2), "inline", a0, info.get("params"), info["body"])

    # ---- JSX ------------------------------------------------------------------------
    handlers: list[dict] = []

    def parse_attrs(i: int) -> tuple[dict, int, bool]:
        attrs: dict[str, tuple[int, int]] = {}
        j = i
        n = len(m)
        while j < n:
            j = skip_ws(m, j)
            c = m[j:j + 1]
            if c == ">":
                return attrs, j + 1, False
            if m.startswith("/>", j):
                return attrs, j + 2, True
            if c == "{":
                close = match(m, j)
                attrs.setdefault("...", (j + 1, close))
                j = close + 1
                continue
            am = re.match(r"[A-Za-z_$][\w$:.-]*", m[j:j + 100])
            if not am:
                j += 1
                continue
            name = am.group(0)
            j += am.end()
            k = skip_ws(m, j)
            if m[k:k + 1] == "=":
                k = skip_ws(m, k + 1)
                if m[k:k + 1] == "{":
                    close = match(m, k)
                    attrs[name] = (k + 1, close)
                    j = close + 1
                elif text[k:k + 1] in "'\"":
                    e = text.find(text[k], k + 1)
                    e = len(text) - 1 if e < 0 else e
                    attrs[name] = (k, e + 1)
                    j = e + 1
                else:
                    j = k
            else:
                attrs[name] = (j, j)
        return attrs, n, True

    def make_handler(tag: str, k: str, a: int, b: int) -> str:
        names, defaults, destr = [], {}, []
        pa = skip_ws(m, a)
        if m.startswith("async", pa):
            pa = skip_ws(m, pa + 5)
        if m.startswith("(", pa):
            pc = match(m, pa)
            if pc > pa and m.startswith("=>", skip_ws(m, pc + 1)) or (pc > pa and m[skip_ws(m, pc + 1)] == ":"):
                names, defaults, destr = _param_names(text, m, pa + 1, pc)
        else:
            im = re.match(rf"({IDENT})\s*=>", m[pa:pa + 80])
            if im:
                names = [im.group(1)]
        handlers.append({"name": f"{tag}.{k}", "kind": "handler", "line": line(a), "span": [a, b], "start": a,
                         "params": names, "defaults": defaults, "props": destr, "attr": k, "top": False})
        me = handlers[-1]
        ref = "@h:" + str(len(handlers) - 1)
        if _JSX_START.search(m, a, b):
            # renderContent={(tab) => <GeneralTab/>}: what the callback renders is the component's too
            hj = find_jsx(a, b)
            if hj:
                me["jsx"] = hj
        return ref

    def parse_element(i: int) -> tuple[dict, int]:
        tm = re.match(r"<([A-Za-z][\w.:-]*)?", m[i:i + 200])
        tag = (tm.group(1) or "") if tm else ""
        attrs, j, selfclose = parse_attrs(i + (tm.end() if tm else 1))
        el = {"tag": tag or "Fragment", "line": line(i), "attrs": {}, "children": [], "text": ""}
        html = bool(tag) and tag[:1].islower()
        for k, (a, b) in attrs.items():
            if html and not HTML_KEEP.match(k):
                continue
            val = _strip(text[a:b], 300)
            seg = m[a:b]
            is_fn = re.match(r"\s*(async\s*)?(\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>|\s*(async\s+)?function\b", seg)
            if is_fn or (k.startswith("on") and "(" in seg and not re.fullmatch(r"\s*[A-Za-z_$][\w$.]*\s*", seg)):
                val = make_handler(tag or "Fragment", k, a, b)
            el["attrs"][k] = val
        if selfclose:
            return el, j
        n = len(m)
        k = j
        texts = []
        keys = []
        while k < n:
            lt = m.find("<", k)
            br = m.find("{", k)
            if lt < 0 and br < 0:
                break
            if br >= 0 and (lt < 0 or br < lt):
                texts.append(m[k:br])
                close = match(m, br)
                tk = _I18N.match(text, br + 1, close) if close > br else None
                if tk:
                    keys.append(tk.group(1))
                el["children"].extend(find_jsx(br + 1, close))
                k = close + 1
                continue
            texts.append(m[k:lt])
            if m.startswith("</", lt):
                gt = m.find(">", lt)
                k = (gt + 1) if gt >= 0 else n
                break
            child, k2 = parse_element(lt)
            el["children"].append(child)
            k = max(k2, lt + 1)
        words = " ".join(" ".join(texts).split())
        if words:
            el["text"] = words[:40]
        elif keys:
            el["text"] = keys[0][:40]   # an i18n key (t('pairing.approve')): better than nothing
        return el, k

    def find_jsx(a: int, b: int) -> list[dict]:
        out = []
        k = a
        while k < b:
            mt = _JSX_START.search(m, k, b)
            if not mt:
                break
            el, end = parse_element(mt.start(1))
            out.append(el)
            k = max(end, mt.end())
        for ce in re.finditer(r"(?<![\w$])(?:React\.)?createElement\(\s*([A-Za-z_$][\w$.]*)", m[a:b]):
            out.append({"tag": ce.group(1), "line": line(a + ce.start()), "attrs": {}, "children": [],
                        "text": "", "via": "createElement"})
        return out

    claimed: list[tuple[int, int]] = []
    for f in sorted(fns, key=lambda f: f["span"][0]):
        a, b = f["span"]
        if any(x <= a and b <= y for x, y in claimed):
            continue
        if not _JSX_START.search(m, max(0, a - 3), b) and "createElement(" not in m[a:b]:
            continue
        f["jsx"] = find_jsx(max(0, a - 3) if m[a:a + 1] != "{" else a, b)
        if f["jsx"]:
            claimed.append((a, b))
            facts["jsx"] = True
        else:
            f.pop("jsx")
    fns.extend(handlers)
    fns_sorted = sorted(fns, key=lambda f: (f["span"][0], -f["span"][1]))
    index_of = {id(f): i for i, f in enumerate(fns_sorted)}
    hmap = {str(i): index_of[id(h)] for i, h in enumerate(handlers)}

    def remap(els):
        for el in els:
            for k, v in list(el["attrs"].items()):
                if v.startswith("@h:"):
                    el["attrs"][k] = "@fn:" + str(hmap[v[3:]])
            remap(el["children"])
    for f in fns_sorted:
        if f.get("jsx"):
            remap(f["jsx"])

    stack: list[int] = []
    for i, f in enumerate(fns_sorted):
        while stack and fns_sorted[stack[-1]]["span"][1] < f["span"][1]:
            stack.pop()
        f["parent"] = stack[-1] if stack else None
        stack.append(i)
    for f in fns_sorted:
        chain = [f["name"]]
        p = f["parent"]
        while p is not None:
            chain.append(fns_sorted[p]["name"])
            p = fns_sorted[p]["parent"]
        f["qual"] = ".".join(reversed(chain))
        f["consts"] = {}
        f["destructs"] = {}
        f["calls"] = []
        f["ws_on"] = []
    # innermost function per stretch of the file: boundaries + owner of each stretch
    events = sorted({0, len(m)} | {f["span"][0] for f in fns_sorted} | {f["span"][1] for f in fns_sorted})
    seg_owner: list[int | None] = []
    oi = 0
    st: list[int] = []
    for x in events:
        while st and fns_sorted[st[-1]]["span"][1] <= x:
            st.pop()
        while oi < len(fns_sorted) and fns_sorted[oi]["span"][0] <= x:
            if fns_sorted[oi]["span"][1] > x:
                while st and fns_sorted[st[-1]]["span"][1] < fns_sorted[oi]["span"][1]:
                    st.pop()
                st.append(oi)
            oi += 1
        while st and fns_sorted[st[-1]]["span"][1] <= x:
            st.pop()
        seg_owner.append(st[-1] if st else None)

    def owner(pos: int) -> int | None:
        k = bisect.bisect_right(events, pos) - 1
        return seg_owner[k] if k >= 0 else None

    fn_by_start: dict[int, int] = {}
    for i, f in enumerate(fns_sorted):
        fn_by_start.setdefault(f["start"], i)

    def fn_at(pos: int, limit: int | None = None) -> int | None:
        """A function whose declaration starts at pos (an inline arrow argument)."""
        for d in range(0, 13):
            i = fn_by_start.get(pos + d)
            if i is not None and m[pos:pos + d].strip() in ("", "async"):
                if limit is None or fns_sorted[i]["span"][1] <= limit + 1:
                    return i
        return None

    # ---- consts and destructures --------------------------------------------------
    for mt in _VAR.finditer(m):
        a = mt.end()
        if _parse_init(m, a):
            continue
        end = expr_end(m, a)
        init = text[a:end].strip()
        if not init:
            continue
        o = owner(mt.start())
        val = _strip(init, 400)
        if o is None:
            if dm[mt.start()] == 0:
                facts["consts"][mt.group(1)] = val
        else:
            fns_sorted[o]["consts"].setdefault(mt.group(1), val)
    for mt in _DESTRUCT.finditer(m):
        a = mt.end()
        end = expr_end(m, a)
        init = m[a:end].strip()
        cm = re.match(r"(?:await\s+)?([A-Za-z_$][\w$.]*)\s*(?:<[^()]*>)?\s*\(", init)
        src_name = cm.group(1) if cm else (init if re.fullmatch(r"[A-Za-z_$][\w$.]*", init) else None)
        if not src_name or src_name in ("import", "require"):
            continue
        o = owner(mt.start())
        target = fns_sorted[o]["destructs"] if o is not None else facts.setdefault("destructs", {})
        for part in mt.group(1).split(","):
            bits = [b.strip() for b in part.split(":") if b.strip()]
            if not bits:
                continue
            key = bits[0].lstrip(".")
            local = re.match(IDENT, bits[-1].split("=")[0].strip())
            if local and re.fullmatch(IDENT, key):
                target[local.group(0)] = [src_name, key, "call" if cm else "value"]

    # ---- calls --------------------------------------------------------------------
    for mt in _CALL.finditer(m):
        callee = re.sub(r"\s+", "", mt.group(1)).replace("?.", ".")
        if callee in KEYWORDS or callee.split(".")[0] in ("function",):
            continue
        if mt.start(1) in name_pos or m[max(0, mt.start(1) - 4):mt.start(1)] == "new ":
            continue
        j = mt.end()
        if m[j:j + 1] == "<":
            k = match_angle(m, j)
            if k < 0:
                continue
            j = skip_ws(m, k + 1)
            if m.startswith("?.", j):
                j += 2
        if m[j:j + 1] == "`":
            e = j + 1
            while e < len(text) and text[e] != "`":
                e += 2 if text[e] == "\\" else 1
            args = [_strip(text[j:e + 1])]
        elif m[j:j + 1] == "(":
            close = match(m, j)
            args = [_strip(text[x:y]) for x, y in split_top(m, j + 1, close)[:MAX_ARGS]]
        else:
            continue
        chain = []
        k = (close if m[j:j + 1] == "(" else e) + 1
        while len(chain) < 6:
            cm = re.match(r"\s*\??\.\s*([A-Za-z_$][\w$]*)\s*(\()", m[k:k + 80])
            if not cm:
                break
            o2 = k + cm.start(2)
            c2 = match(m, o2)
            first = split_top(m, o2 + 1, c2)[:1]
            chain.append([cm.group(1), _strip(text[first[0][0]:first[0][1]], 120) if first else ""])
            k = c2 + 1
        if callee.split(".")[0] in ("if", "for", "while", "switch", "catch", "return", "typeof", "await"):
            continue
        o = owner(mt.start())
        rec = {"c": callee, "l": line(mt.start()), "a": args}
        if chain:
            rec["ch"] = chain
        if o is None:
            facts.setdefault("top_calls", []).append(rec)
        else:
            fns_sorted[o]["calls"].append(rec)
    for f in fns_sorted:
        a, b = f["span"]
        if _AUTH.search(m, a, b):
            f["auth"] = True
    # `new X(...)` too: new WebSocket(url), new EventSource(url)
    for mt in re.finditer(r"\bnew\s+([A-Z][\w$.]*)\s*\(", m):
        o = owner(mt.start())
        close = match(m, mt.end() - 1)
        args = [_strip(text[x:y]) for x, y in split_top(m, mt.end(), close)[:MAX_ARGS]]
        rec = {"c": "new " + mt.group(1), "l": line(mt.start()), "a": args}
        (fns_sorted[o]["calls"] if o is not None else facts.setdefault("top_calls", [])).append(rec)

    # ---- websocket subscriptions (`msg.type === 'message:new'`, `case 'x':`) ------
    facts["ws_file"] = bool(re.search(r"WebSocket|\bonmessage\b|socket\.on\(|\bws\b|useWebSocket|[Ww]s[A-Z]\w*|websocket", m))
    for mt in _WS_ON.finditer(text):
        val = mt.group(2) if mt.group(2) is not None else mt.group(4)
        if not EVENT_SHAPE.match(val) or m[mt.start()] == " ":
            continue
        if mt.group(4) is not None:
            sw = m.rfind("switch", 0, mt.start())
            if sw < 0 or ".type" not in m[sw:sw + 80]:
                continue
        o = owner(mt.start())
        rec = [val, line(mt.start())]
        (fns_sorted[o]["ws_on"] if o is not None else facts.setdefault("top_ws_on", [])).append(rec)

    # ---- server routes ------------------------------------------------------------
    for mt in _ROUTE.finditer(m):
        obj, meth = mt.group(1), mt.group(2)
        j = mt.end()
        if m[j:j + 1] == "<":
            k = match_angle(m, j)
            if k < 0:
                continue
            j = skip_ws(m, k + 1)
        if m[j:j + 1] != "(":
            continue
        close = match(m, j)
        spans = split_top(m, j + 1, close)
        if not spans:
            continue
        o = owner(mt.start())
        if meth == "route":
            b0 = skip_ws(m, spans[0][0])
            if m[b0:b0 + 1] != "{":
                continue
            keys = obj_keys(m, b0, match(m, b0))
            pspan = keys.get("url") or keys.get("path")
            if not pspan:
                continue
            methods = text[keys["method"][0]:keys["method"][1]] if "method" in keys else "'GET'"
            hspan = keys.get("handler")
            handler = None
            if hspan:
                hf = fn_at(skip_ws(m, hspan[0]), hspan[1])
                handler = ["fn", hf] if hf is not None else ["ref", _strip(text[hspan[0]:hspan[1]], 120)]
            for mm in re.findall(r"[A-Za-z]+", methods) or ["GET"]:
                facts["routes"].append({"method": mm.upper(), "path": _literal(text, *pspan),
                                        "path_expr": _strip(text[pspan[0]:pspan[1]], 200), "obj": obj, "scope": o,
                                        "line": line(mt.start()), "handler": handler,
                                        "opts": _strip(text[b0:match(m, b0) + 1], 600)})
            continue
        pa, pb = spans[0]
        pexpr = text[pa:pb].strip()
        if not re.match(r"(['\"`])/", pexpr):
            # fastify.get(somePath, handler): a route whose path the atlas can't read
            scope_params = fns_sorted[o]["params"] if o is not None else []
            if len(spans) >= 2 and (obj in scope_params or obj in ("fastify", "app", "router", "server", "instance")) \
                    and re.fullmatch(r"[A-Za-z_$][\w$.]*|`[^`]*`", pexpr) and meth != "all" \
                    and fn_at(skip_ws(m, spans[-1][0]), spans[-1][1]) is not None:
                facts["routes"].append({"method": meth.upper(), "path": None, "path_expr": _strip(pexpr, 200),
                                        "obj": obj, "scope": o, "line": line(mt.start()),
                                        "handler": ["fn", fn_at(skip_ws(m, spans[-1][0]), spans[-1][1])], "opts": ""})
            continue
        handler = None
        if len(spans) > 1:
            hs = spans[-1]
            hf = fn_at(skip_ws(m, hs[0]), hs[1])
            handler = ["fn", hf] if hf is not None else ["ref", _strip(text[hs[0]:hs[1]], 120)]
        opts = _strip(text[spans[1][0]:spans[1][1]], 600) if len(spans) > 2 else ""
        facts["routes"].append({"method": "ALL" if meth == "all" else meth.upper(), "path": _literal(text, pa, pb),
                                "path_expr": _strip(pexpr, 200), "obj": obj, "scope": o,
                                "line": line(mt.start()), "handler": handler, "opts": opts})

    # ---- register / use / addHook / decorate --------------------------------------
    for mt in re.finditer(r"(?<![\w$])([A-Za-z_$][\w$]*)\s*\.\s*(register|addHook|decorate|decorateRequest|use)\s*\(", m):
        obj, what = mt.group(1), mt.group(2)
        o_open = mt.end() - 1
        close = match(m, o_open)
        spans = split_top(m, o_open + 1, close)
        if not spans:
            continue
        o = owner(mt.start())
        rec = {"obj": obj, "kind": what, "scope": o, "line": line(mt.start())}

        def target(span):
            a0 = skip_ws(m, span[0])
            hf = fn_at(a0, span[1])
            return ["fn", hf] if hf is not None else ["ref", _strip(text[span[0]:span[1]], 160)]
        if what in ("register", "use"):
            first_is_path = re.match(r"\s*(['\"`])/", text[spans[0][0]:spans[0][1]])
            if what == "use" and first_is_path and len(spans) > 1:
                rec["prefix"] = _literal(text, *spans[0])
                rec["target"] = target(spans[-1])
            else:
                rec["target"] = target(spans[0])
                if len(spans) > 1:
                    opt = text[spans[1][0]:spans[1][1]]
                    pm = re.search(r"prefix\s*:\s*(['\"`])([^'\"`$]*)\1", opt)
                    if pm:
                        rec["prefix"] = pm.group(2)
                    elif re.search(r"\bprefix\b", opt):
                        pm = re.search(r"prefix\s*:\s*([^,}]+)", opt)
                        rec["prefix_expr"] = _strip(pm.group(1) if pm else "prefix", 120)
        else:
            if len(spans) < 2:
                continue
            rec["name"] = _literal(text, *spans[0]) or _strip(text[spans[0][0]:spans[0][1]], 60)
            rec["target"] = target(spans[1])
        facts["registers"].append(rec)

    # ---- registries and plugin manifests --------------------------------------------
    for mt in re.finditer(r"(?<![\w$])(?:[A-Za-z_$][\w$]*\s*\.\s*)?(register[A-Z]\w*|define[A-Z]\w*)\s*\(\s*\{", m):
        b0 = mt.end() - 1
        b1 = match(m, b0)
        keys = obj_keys(m, b0, b1)
        kind = mt.group(1)
        idv = _literal(text, *keys["id"]) if "id" in keys else None
        if kind.startswith("define"):
            if idv and ("serverRoutes" in keys or kind == "definePlugin"):
                facts["plugin"] = idv
                if "serverRoutes" in keys:
                    sr = keys["serverRoutes"]
                    facts["plugin_routes_fn"] = fn_at(skip_ws(m, sr[0]), sr[1])
            continue
        for kk, (ka, kb) in keys.items():
            im = re.fullmatch(r"\s*([A-Za-z_$][\w$]*)\s*", m[ka:kb])
            if im and im.group(1)[:1].isupper() and kind.startswith("register"):
                facts.setdefault("registered_refs", []).append(im.group(1))
        idv = idv or (_literal(text, *keys["kind"]) if "kind" in keys else None) or \
            (_literal(text, *keys["path"]) if "path" in keys else None)
        comp = None
        comp_key = None
        for ck in ("View", "Component", "component", "element", "render", "Panel", "Page", "Inline", "Card"):
            if ck not in keys:
                continue
            a, b = keys[ck]
            seg = m[a:b]
            ident = re.fullmatch(r"\s*([A-Z][\w$]*)\s*", seg)
            if ident:
                comp = ["ref", ident.group(1)]
            else:
                tm = re.search(r"createElement\(\s*([A-Z][\w$.]*)|<([A-Z][\w$.]*)", seg)
                if tm:
                    comp = ["ref", tm.group(1) or tm.group(2)]
                else:
                    hf = fn_at(skip_ws(m, a), b)
                    if hf is not None:
                        comp = ["fn", hf]
            comp_key = ck
            break
        if comp is None:
            continue
        facts["registries"].append({"kind": kind[len("register"):], "id": idv, "comp": comp, "key": comp_key,
                                    "label": _literal(text, *keys["label"]) if "label" in keys else None,
                                    "line": line(mt.start()), "scope": owner(mt.start())})
    if facts["plugin"] is None:
        pm = re.search(r"[Mm]anifest\b[^=\n]*=\s*\{[^}]*?\bid\s*:\s*(['\"])([\w-]+)\1", text)
        if pm:
            facts["plugin"] = pm.group(2)

    rr = []
    for mt in re.finditer(r"<Route\b([^>]*?)/?>", text):
        attrs = mt.group(1)
        pm = re.search(r"path\s*=\s*\{?\s*(['\"])([^'\"]*)\1", attrs)
        cm = re.search(r"element\s*=\s*\{\s*<\s*([A-Z][\w.]*)|[Cc]omponent\s*=\s*\{\s*([A-Z][\w.]*)", attrs)
        if cm and (pm or re.search(r"\bindex\b", attrs)):
            rr.append({"path": pm.group(2) if pm else "", "comp": cm.group(1) or cm.group(2), "line": line(mt.start())})
    for mt in re.finditer(r"\{\s*path\s*:\s*(['\"])([^'\"]*)\1\s*,[^{}]*?(?:element\s*:\s*<\s*([A-Z][\w.]*)|[Cc]omponent\s*:\s*([A-Z][\w.]*))", text):
        rr.append({"path": mt.group(2), "comp": mt.group(3) or mt.group(4), "line": line(mt.start())})
    facts["router"] = rr

    toks: set[str] = set()
    for mt in re.finditer(r"(['\"])((?:\\.|(?!\1)[^\n]){1,400}?)\1|`([^`]{1,3000})`", text):
        for t in _STR_TOKENS.findall(mt.group(2) or mt.group(3) or ""):
            if len(t) > 2:
                toks.add(t)
    facts["strings"] = sorted(toks)
    # route-like fragments in strings: `${routeBase}/music/cover/${a.key}` -> /music/cover/:p
    paths: set[str] = set()
    for mt in re.finditer(r"(['\"`])((?:\\.|(?!\1)[^\n]){1,400}?)\1", text):
        body = re.sub(r"\$\{[^}]*\}", ":p", mt.group(2))
        for pm in re.finditer(r"(?:/[A-Za-z][\w.-]*|/:p)(?:/(?:[\w.-]+|:p))+", body):
            if len(paths) < 400:
                paths.add(pm.group(0))
    facts["paths"] = sorted(paths)
    # how often each top-level name appears in code (more than its definition = used as a value)
    uses = {}
    for f in fns:
        if f.get("top") and f["name"] and re.fullmatch(r"[A-Za-z_$][\w$]*", f["name"]):
            uses[f["name"]] = 0
    for local in exports.values():
        if isinstance(local, str) and re.fullmatch(r"[A-Za-z_$][\w$]*", local):
            uses[local] = 0
    if uses:
        for w in re.findall(r"(?<![\w$.])([A-Za-z_$][\w$]*)", m):
            if w in uses:
                uses[w] += 1
    facts["name_uses"] = {k: v for k, v in uses.items() if v > 1}
    for f in fns_sorted:
        f.pop("start", None)
    facts["functions"] = fns_sorted
    schema = extract_schema(text, m, line, match, split_top)
    if schema:
        facts["schema"] = schema
    return facts


_CSS_CLASS = re.compile(r"\.(-?[_a-zA-Z][\w-]*)")


def extract_css(rel: str, text: str) -> dict:
    nc = re.sub(r"/\*.*?\*/", lambda mt: re.sub(r"[^\n]", " ", mt.group(0)), text, flags=re.S)
    line = _Lines(nc)
    classes: dict[str, int] = {}
    # selectors only: the text before each `{` (not declarations like `.5em` or url(a.png))
    last = 0
    for mt in re.finditer(r"[{}]", nc):
        if mt.group(0) == "{":
            a = last
            sel = nc[a:mt.start()]
            if ";" in sel:
                a += sel.rindex(";") + 1
                sel = nc[a:mt.start()]
            for cm in _CSS_CLASS.finditer(sel):
                if not cm.group(1)[:1].isdigit():
                    classes.setdefault(cm.group(1), line(a + cm.start()))
        last = mt.end()
    imports = re.findall(r"@import\s+(?:url\()?['\"]?([^'\")\s;]+)", nc)
    return {"v": FACTS_VERSION, "rel": rel, "css": True, "classes": classes, "css_imports": imports}
