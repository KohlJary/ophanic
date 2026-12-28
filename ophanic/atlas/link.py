"""Link per-file facts into one graph: the atlas.

    pages ──navigates──▸ pages
    pages ──renders──▸ components ──contains──▸ elements ──triggers──▸ functions
    functions ──calls / prop──▸ functions ──hits──▸ endpoints ──handled_by──▸ functions
    functions ──touches──▸ stores    functions ──emits──▸ ws events ──handled_by──▸ functions

Everything static analysis can't pin down goes in `unresolved`, per layer,
with the file and line: a dynamic URL is reported, never guessed into an edge.
Framework knowledge is in small tables here (Fastify/Express routes, React,
fetch/axios clients, registries); see FRAMEWORKS for what's covered.
"""
from __future__ import annotations

import json
import os
import re
from collections import defaultdict, deque
from pathlib import Path

from ..library.react import resolve_module
from .facts import EVENT_SHAPE, IDENT
from .schema import link_schema

FRAMEWORKS = {
    "server": ["fastify (routes, register prefixes, addHook, decorate, plugin serverRoutes)",
               "express-style app/router.get|post + use('/prefix', router)"],
    "client": ["react (JSX, createElement, registries like registerView, react-router <Route>/{path, element})",
               "fetch / axios / ky clients and wrapper functions around them",
               "websocket events: {type: 'ns:event'} payloads and msg.type === 'ns:event' handlers"],
    "next": ["Next.js file routes (app/ and pages/), Express routers by file: not yet"],
}

DB_ROOTS = {"db", "tx", "trx", "prisma", "knex", "pool", "database", "conn", "connection", "sql", "orm", "em",
            "drizzle", "client", "redis", "kv", "store", "repo", "repository", "mongo", "collection", "Model"}
DB_METHODS = {"select", "insert", "update", "delete", "execute", "query", "transaction", "findMany", "findFirst",
              "findUnique", "findOne", "find", "create", "createMany", "upsert", "updateMany", "deleteMany",
              "aggregate", "count", "raw", "get", "set", "del", "hget", "hset", "lpush", "rpush", "publish",
              "insertOne", "insertMany", "updateOne", "deleteOne", "selectDistinct", "batch", "run", "all"}
FS_WRITE = {"writeFile", "writeFileSync", "appendFile", "appendFileSync", "createWriteStream", "unlink",
            "unlinkSync", "rm", "rmSync", "rename", "renameSync", "mkdir", "mkdirSync", "copyFile"}
WS_EMIT = re.compile(r"^(\w*[Bb]roadcast\w*|emit\w*|publish\w*|notify\w*|sendTo\w*|send|wsSend|sendWs\w*|push\w*ToChannel|rpc|sendRpc\w*)$")
QUEUE = re.compile(r"^(enqueue\w*|queue\w*|schedule\w*|dispatch\w*Job)$")
EXTERNAL = re.compile(r"^(sendEmail|sendMail|sendNotification|webpush\.\w+|signedGet|signedPost|deliver\w*)$")
NAV_VIEW = {"openView", "showView", "setActiveView", "setView", "navigateToView", "selectView", "goToView"}
NAV_PATH = {"navigate", "push", "replace", "navigateTo", "setLocation", "redirect"}
HTTP_LIBS = {"axios", "ky", "got", "ofetch", "$fetch", "superagent"}
HTTP_VERBS = {"get", "post", "put", "patch", "delete", "head", "options"}
M0 = "\x00"


def _marker(name: str) -> str:
    return f"{M0}{name}{M0}"


def has_marker(s: str) -> bool:
    return M0 in s


def leading_marker(s: str) -> bool:
    return s.startswith(M0)


def clean_url(s: str) -> str:
    """Interior markers become route params (`/channels/:channelId`)."""
    return re.sub(rf"{M0}([^{M0}]+){M0}", lambda mt: ":" + mt.group(1).lstrip("~").split(".")[-1], s)


# ---- module resolution -------------------------------------------------------------

class Resolver:
    def __init__(self, root: Path, files: set[str]):
        self.root = root
        self.files = files
        self.pkgs: dict[str, tuple[str, dict]] = {}
        for rel in files:
            pass
        self._cache: dict[tuple[str, str], str | None] = {}
        self._find_packages()

    def _find_packages(self):
        from ..library.core import IGNORE_DIRS
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS and not d.startswith(".")]
            if "package.json" in filenames:
                try:
                    pj = json.loads((Path(dirpath) / "package.json").read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(pj, dict) and pj.get("name"):
                    rel = Path(os.path.relpath(dirpath, self.root)).as_posix()
                    self.pkgs[pj["name"]] = ("" if rel == "." else rel, pj)

    def package_of(self, rel: str) -> tuple[str, dict] | None:
        best = None
        for name, (d, pj) in self.pkgs.items():
            if d == "" or rel.startswith(d + "/"):
                if best is None or len(d) > len(best[1][0]):
                    best = (name, (d, pj))
        return (best[0], best[1][1]) if best else None

    def _rel(self, p: Path) -> str | None:
        try:
            r = p.resolve().relative_to(self.root.resolve()).as_posix()
        except ValueError:
            return None
        return r if r in self.files else None

    def resolve(self, frm: str, spec: str) -> str | None:
        key = (frm, spec)
        if key in self._cache:
            return self._cache[key]
        out = None
        if spec.startswith("."):
            p = resolve_module(self.root / frm, spec)
            out = self._rel(p) if p else None
        else:
            name = spec
            sub = ""
            parts = spec.split("/")
            if spec.startswith("@") and len(parts) >= 2:
                name, sub = "/".join(parts[:2]), "/".join(parts[2:])
            else:
                name, sub = parts[0], "/".join(parts[1:])
            if name in self.pkgs:
                d, pj = self.pkgs[name]
                base = self.root / d if d else self.root
                cands = []
                ex = pj.get("exports")
                key2 = "./" + sub if sub else "."
                if isinstance(ex, dict):
                    v = ex.get(key2)
                    if isinstance(v, dict):
                        v = v.get("source") or v.get("import") or v.get("default") or v.get("types")
                    if isinstance(v, str):
                        cands.append(v)
                elif isinstance(ex, str) and not sub:
                    cands.append(ex)
                if not sub:
                    for k in ("source", "main", "module", "types"):
                        if isinstance(pj.get(k), str):
                            cands.append(pj[k])
                    cands += ["src/index", "index"]
                else:
                    cands += [f"src/{sub}", sub]
                for c in cands:
                    c2 = c.replace("./", "", 1) if c.startswith("./") else c
                    # built output -> source
                    for variant in (c2, re.sub(r"^dist/", "src/", c2), re.sub(r"\.d\.ts$|\.js$", "", re.sub(r"^dist/", "src/", c2))):
                        p = resolve_module(base / "x", "./" + variant)
                        r = self._rel(p) if p else None
                        if r:
                            out = r
                            break
                    if out:
                        break
        self._cache[key] = out
        return out


# ---- the linker ----------------------------------------------------------------------

REQUEST_HOOKS = {"onRequest", "preParsing", "preValidation", "preHandler", "preSerialization", "onSend", "onResponse",
                 "onError", "onTimeout", "onRequestAbort"}


class Atlas:
    """The linked graph, built from facts. Node ids:

        page:<kind>:<id>    fn:<file>#<qual>    ep:<METHOD> <path>
        el:<file>:<line>:<tag>    ws:<event>    store:<kind>:<what>
    """

    def __init__(self, root: Path, facts: dict[str, dict], api_prefixes=("/api",), depth: int = 3):
        self.root = root
        self.facts = facts
        self.api_prefixes = tuple(api_prefixes)
        self.depth = depth
        self.res = Resolver(root, set(facts))
        self.nodes: dict[str, dict] = {}
        self.edges: list[dict] = []
        self._edge_keys: set = set()
        self.unresolved: dict[str, list[dict]] = {"sitemap": [], "views": [], "endpoints": [], "calls": []}
        self.fn_ids: dict[tuple[str, int], str] = {}
        self.side: dict[str, str] = {}
        self._summ: dict = {}
        self.shared: list[dict] = []
        self.compared: list[dict] = []  # columns compared across tables (schema.py)
        self.calls_out: dict[str, list] = defaultdict(list)  # fnid -> [(kind, target, line, extra)]
        self.unresolved_calls: dict[str, int] = defaultdict(int)

    # ---- graph helpers
    def node(self, nid: str, kind: str, name: str, file: str | None = None, line: int | None = None, **meta) -> str:
        if nid not in self.nodes:
            n = {"id": nid, "kind": kind, "name": name}
            if file:
                n["file"] = file
            if line:
                n["line"] = line
            n.update({k: v for k, v in meta.items() if v not in (None, [], {}, "")})
            self.nodes[nid] = n
        return nid

    def edge(self, a: str, b: str, kind: str, **meta) -> None:
        key = (a, b, kind)
        if key in self._edge_keys:
            return
        self._edge_keys.add(key)
        e = {"from": a, "to": b, "kind": kind}
        e.update({k: v for k, v in meta.items() if v not in (None, [], {}, "")})
        self.edges.append(e)

    # ---- functions
    def fid(self, rel: str, idx: int) -> str:
        key = (rel, idx)
        if key not in self.fn_ids:
            f = self.facts[rel]["functions"][idx]
            base = f"fn:{rel}#{f['qual']}"
            nid = base
            if nid in self.nodes and self.nodes[nid].get("_idx") != idx:
                nid = f"{base}@{f['line']}"
            self.fn_ids[key] = nid
            self.node(nid, "function", f["qual"], rel, f["line"], side=self.side.get(rel), fkind=f["kind"], _idx=idx)
        return self.fn_ids[key]

    def fn(self, rel: str, idx: int) -> dict:
        return self.facts[rel]["functions"][idx]

    def top_index(self, rel: str) -> dict[str, int]:
        cache = self.facts[rel].setdefault("_top", None)
        if cache is None:
            cache = {}
            for i, f in enumerate(self.facts[rel]["functions"]):
                if f["parent"] is None and f["kind"] != "handler":
                    cache.setdefault(f["name"], i)
            self.facts[rel]["_top"] = cache
        return cache

    def children(self, rel: str, idx: int | None) -> dict[str, int]:
        key = "_kids"
        allk = self.facts[rel].get(key)
        if allk is None:
            allk = defaultdict(dict)
            for i, f in enumerate(self.facts[rel]["functions"]):
                if f["parent"] is not None and f["kind"] != "handler":
                    allk[f["parent"]].setdefault(f["name"], i)
            self.facts[rel][key] = allk
        return allk.get(idx, {})

    # ---- name resolution
    def export_target(self, rel: str, name: str, depth: int = 0):
        """What `name` exported from rel is: ('fn', rel, idx) | ('const', rel, name) | ('module', rel) | None."""
        if depth > 8 or rel not in self.facts or self.facts[rel].get("css"):
            return None
        fx = self.facts[rel]
        if name == "*":
            return ("module", rel)
        local = fx["exports"].get(name)
        if local == "@default":
            return ("default_expr", rel)
        if local:
            return self.module_name(rel, local, depth + 1)
        for spec, imported, exported in fx["reexports"]:
            if exported == name or exported == "*":
                tgt = self.res.resolve(rel, spec)
                if tgt:
                    if exported == "*" and imported == "*":
                        r = self.export_target(tgt, name, depth + 1)
                        if r:
                            return r
                    elif exported == name:
                        return self.export_target(tgt, imported, depth + 1) if imported != "*" else ("module", tgt)
        return None

    def module_name(self, rel: str, name: str, depth: int = 0):
        fx = self.facts[rel]
        top = self.top_index(rel)
        if name in top:
            return ("fn", rel, top[name])
        if name in fx["consts"]:
            return ("const", rel, name)
        if name in fx["imports"]:
            spec, imported = fx["imports"][name]
            tgt = self.res.resolve(rel, spec)
            if tgt is None:
                return ("external", spec, imported)
            return self.export_target(tgt, imported, depth + 1)
        return None

    def resolve_name(self, rel: str, idx: int | None, name: str):
        """Scope lookup from inside function idx: nested functions, consts, params, then the module."""
        fns = self.facts[rel]["functions"]
        cur = idx
        while cur is not None:
            f = fns[cur]
            kid = self.children(rel, cur).get(name)
            if kid is not None:
                return ("fn", rel, kid)
            if name in f["consts"]:
                return ("lconst", rel, cur, name)
            if name in f["destructs"]:
                return ("destruct", rel, cur, name)
            if name in f["params"]:
                return ("param", rel, cur, name)
            if name in f["props"]:
                return ("prop", rel, cur, name)
            cur = f["parent"]
        r = self.module_name(rel, name)
        if r is None and name in self.facts[rel].get("destructs", {}):
            return ("destruct", rel, None, name)
        return r

    def callee_fn(self, rel: str, idx: int | None, callee: str):
        """A call's target: ('fn', rel, idx) | ('prop', comp_rel, comp_idx, name) | None."""
        parts = callee.split(".")
        if parts[0] == "this" and len(parts) == 2:
            same = [i for i, f in enumerate(self.facts[rel]["functions"]) if f["name"] == parts[1] and f["kind"] == "method"]
            return ("fn", rel, same[0]) if len(same) == 1 else None
        if len(parts) == 2 and parts[0] == "props":
            comp = self._comp_of(rel, idx)
            return ("prop", rel, comp, parts[1]) if comp is not None else None
        b = self.resolve_name(rel, idx, parts[0])
        if b is None:
            return None
        if len(parts) == 1:
            if b[0] == "fn":
                return b
            if b[0] in ("prop",):
                return b
            if b[0] == "destruct":
                return self._destruct_fn(b)
            if b[0] == "lconst":
                return self._alias_fn(rel, b[2], self.fn(rel, b[2])["consts"][parts[0]])
            if b[0] == "const":
                return self._alias_fn(b[1], None, self.facts[b[1]]["consts"][b[2]])
            return None
        # a.b(...)
        if b[0] == "module":
            t = self.export_target(b[1], parts[1])
            return t if t and t[0] == "fn" else None
        if b[0] in ("const", "lconst", "default_expr", "fn"):
            mrel = b[1]
            same = [i for i, f in enumerate(self.facts[mrel]["functions"])
                    if f["name"] == parts[-1] and f["kind"] in ("method", "property")]
            if len(same) == 1:
                return ("fn", mrel, same[0])
        return None

    def _alias_fn(self, rel: str, idx: int | None, expr: str):
        mt = re.fullmatch(rf"\s*(?:await\s+)?({IDENT})\s*;?", expr)
        if mt:
            b = self.resolve_name(rel, idx, mt.group(1))
            if b and b[0] == "fn":
                return b
        return None

    def _destruct_fn(self, b):
        _, rel, idx, name = b
        src, key, how = (self.fn(rel, idx)["destructs"] if idx is not None else self.facts[rel]["destructs"])[name]
        if how != "call":
            # const { a } = props / obj
            if src == "props" or (idx is not None and src in self.fn(rel, idx)["params"]):
                comp = self._comp_of(rel, idx)
                return ("prop", rel, comp, key) if comp is not None else None
            return None
        hb = self.callee_fn(rel, idx, src)
        if hb and hb[0] == "fn":
            _, hrel, hidx = hb
            kid = self.children(hrel, hidx).get(key)
            if kid is not None:
                return ("fn", hrel, kid)
            hf = self.fn(hrel, hidx)
            if key in hf["consts"]:
                return self._alias_fn(hrel, hidx, hf["consts"][key])
        return None

    def _comp_of(self, rel: str, idx: int | None) -> int | None:
        """The outermost function containing idx (the component a handler lives in)."""
        if idx is None:
            return None
        fns = self.facts[rel]["functions"]
        cur = idx
        while fns[cur]["parent"] is not None:
            cur = fns[cur]["parent"]
        return cur

    # ---- symbolic evaluation of URLs and methods
    def ev(self, expr: str, rel: str, idx: int | None, depth: int = 0) -> str | None:
        """A string expression's value, with unbound params as markers; None when unknowable."""
        if depth > 6 or expr is None:
            return None
        e = expr.strip().rstrip(";").strip()
        while e.endswith("!"):
            e = e[:-1].strip()
        e = re.sub(r"\s+as\s+[\w.<>\[\]|' ]+$", "", e)
        if not e:
            return None
        if e[0] in "'\"" and e[-1] == e[0] and e.count(e[0]) == 2:
            return e[1:-1]
        if e[0] == "`" and e[-1] == "`":
            return self._template(e[1:-1], rel, idx, depth)
        if e.startswith("(") and e.endswith(")") and _balanced(e[1:-1]):
            return self.ev(e[1:-1], rel, idx, depth + 1)
        tern = _split_ternary(e)
        if tern:
            for branch in (tern[2], tern[1]):
                v = self.ev(branch, rel, idx, depth + 1)
                if v is not None and not leading_marker(v):
                    return v
            return None
        for op in ("??", "||"):
            parts = _split_top(e, op)
            if len(parts) > 1:
                for p in parts:
                    v = self.ev(p, rel, idx, depth + 1)
                    if v is not None:
                        return v
                return None
        plus = _split_top(e, "+")
        if len(plus) > 1:
            vals = [self.ev(p, rel, idx, depth + 1) for p in plus]
            if all(v is not None for v in vals):
                return "".join(vals)
            return None
        mt = re.fullmatch(r"(?:encodeURIComponent|String|encodeURI)\((.*)\)", e)
        if mt:
            v = self.ev(mt.group(1), rel, idx, depth + 1)
            return v if v is not None else _marker("~" + _last_ident(mt.group(1)))
        mt = re.fullmatch(rf"({IDENT})((?:\.{IDENT})*)", e)
        if mt:
            return self._ident(mt.group(1), mt.group(2)[1:] if mt.group(2) else "", rel, idx, depth)
        return None

    def _ident(self, name: str, path: str, rel: str, idx: int | None, depth: int) -> str | None:
        b = self.resolve_name(rel, idx, name)
        if b is None:
            conv = self.conventions.get(name)
            if conv:
                return self._convention(conv, rel)
            return None
        kind = b[0]
        if kind == "lconst":
            expr = self.fn(rel, b[2])["consts"][name]
            if path:
                v = _obj_get(expr, path)
                return self.ev(v, rel, b[2], depth + 1) if v is not None else None
            return self.ev(expr, rel, b[2], depth + 1)
        if kind == "const":
            expr = self.facts[b[1]]["consts"][b[2]]
            if path:
                v = _obj_get(expr, path)
                return self.ev(v, b[1], None, depth + 1) if v is not None else None
            return self.ev(expr, b[1], None, depth + 1)
        if kind in ("param", "prop"):
            key = path.split(".")[-1] if path else name
            conv = self.conventions.get(key)
            if conv:
                return self._convention(conv, rel)
            return _marker(name + ("." + path if path else ""))
        if kind == "destruct":
            src, key, how = (self.fn(rel, b[2])["destructs"] if b[2] is not None else self.facts[rel]["destructs"])[name]
            if name in self.conventions:
                return self._convention(self.conventions[name], rel)
            if how == "value" and b[2] is not None and src in self.fn(rel, b[2])["params"]:
                return _marker(src + "." + key + ("." + path if path else ""))
            return None
        return None

    def _template(self, body: str, rel: str, idx: int | None, depth: int) -> str:
        out = []
        i = 0
        n = len(body)
        while i < n:
            j = body.find("${", i)
            if j < 0:
                out.append(body[i:])
                break
            out.append(body[i:j])
            d = 0
            k = j + 1
            while k < n:
                if body[k] == "{":
                    d += 1
                elif body[k] == "}":
                    d -= 1
                    if d == 0:
                        break
                k += 1
            inner = body[j + 2:k]
            v = self.ev(inner, rel, idx, depth + 1)
            out.append(v if v is not None else _marker("~" + _last_ident(inner)))
            i = k + 1
        return "".join(out)

    def _convention(self, conv: str, rel: str) -> str | None:
        pid = self.plugin_of(rel)
        if "{id}" in conv:
            return conv.replace("{id}", pid) if pid else None
        return conv

    # ---- http summaries
    def http_sites(self, rel: str, idx: int):
        """Direct HTTP calls in a function: (method expr value, url value, line, lib)."""
        out = []
        f = self.fn(rel, idx)
        for c in f["calls"]:
            callee = c["c"]
            parts = callee.split(".")
            last = parts[-1]
            args = c["a"]
            if not args:
                continue
            url = meth = None
            lib = None
            if callee in ("fetch", "window.fetch", "globalThis.fetch", "self.fetch") or last == "$fetch":
                url = self.ev(args[0], rel, idx)
                meth = self._method_from_opts(args[1] if len(args) > 1 else None, rel, idx)
                lib = "fetch"
            elif callee in ("new EventSource",):
                url, meth, lib = self.ev(args[0], rel, idx), "GET", "sse"
            elif len(parts) == 2 and last in HTTP_VERBS and self._is_http_client(rel, idx, parts[0]):
                url, meth, lib = self.ev(args[0], rel, idx), last.upper(), parts[0]
            elif callee in HTTP_LIBS:
                if args[0].startswith("{"):
                    url = self.ev(_obj_get(args[0], "url") or "", rel, idx)
                    meth = self._method_from_opts(args[0], rel, idx)
                else:
                    url = self.ev(args[0], rel, idx)
                    meth = self._method_from_opts(args[1] if len(args) > 1 else None, rel, idx)
                lib = callee
            else:
                continue
            out.append({"method": meth, "url": url, "line": c["l"], "lib": lib, "raw": args[0][:120]})
        return out

    def _is_http_client(self, rel: str, idx: int | None, name: str) -> bool:
        if name in HTTP_LIBS:
            return True
        b = self.resolve_name(rel, idx, name)
        if not b:
            return False
        if b[0] == "external":
            return b[1] in HTTP_LIBS
        if b[0] in ("const", "lconst"):
            expr = self.facts[b[1]]["consts"][name] if b[0] == "const" else self.fn(rel, b[2])["consts"][name]
            return bool(re.match(r"(axios|ky|ofetch)\.(create|extend)\(", expr))
        return False

    def _method_from_opts(self, opts: str | None, rel: str, idx: int | None) -> str | None:
        if not opts:
            return "GET"
        o = opts.strip()
        if o.startswith("{"):
            v = _obj_get(o, "method")
            if v is not None:
                return self.ev(v, rel, idx)
            spread = re.findall(rf"\.\.\.\s*({IDENT})", o)
            for s in spread:
                vv = self._ident(s, "method", rel, idx, 0)
                if vv is not None:
                    return vv
            return "GET"
        v = self._ident(o, "method", rel, idx, 0) if re.fullmatch(IDENT, o) else None
        return v if v is not None else "GET"

    def summary(self, rel: str, idx: int, stack=None) -> list[dict]:
        """Every HTTP call this function makes, directly or through the functions it
        calls, with the callee's params filled in from this function's arguments."""
        key = (rel, idx)
        if key in self._summ:
            return self._summ[key]
        stack = stack or set()
        if key in stack or len(stack) > 8:
            return []
        stack = stack | {key}
        out = []
        for s in self.http_sites(rel, idx):
            out.append(dict(s, origin=[rel, s["line"]], via=[]))
        f = self.fn(rel, idx)
        for c in f["calls"]:
            t = self.callee_fn(rel, idx, c["c"])
            targets = []
            if t and t[0] == "fn":
                targets = [(t[1], t[2])]
            elif t and t[0] == "prop" and t[2] is not None:
                # a function handed down as a prop: <EpicCard act={act}> ... act('/goals/x', 'POST')
                inv = self._fid_inv()
                targets = [inv[x] for x in getattr(self, "prop_bind", {}).get((t[1], t[2], t[3]), []) if x in inv]
            for grel, gidx in targets:
                if (grel, gidx) == key:
                    continue
                self._summ_one(grel, gidx, stack, c, rel, idx, out)
        self._summ[key] = out
        return out

    def _fid_inv(self) -> dict[str, tuple[str, int]]:
        inv = getattr(self, "_inv", None)
        if inv is None or len(inv) != len(self.fn_ids):
            inv = {v: k for k, v in self.fn_ids.items()}
            self._inv = inv
        return inv

    def _summ_one(self, grel, gidx, stack, c, rel, idx, out):
        if True:
            for s in self.summary(grel, gidx, stack):
                if not (has_marker(s["url"] or "") or has_marker(s["method"] or "")):
                    continue  # already complete below: the callee owns that edge
                g = self.fn(grel, gidx)
                url = self._subst(s["url"], g, grel, gidx, c, rel, idx)
                meth = self._subst(s["method"], g, grel, gidx, c, rel, idx)
                out.append(dict(s, url=url, method=meth, via=[self.fid(grel, gidx)] + s["via"], call_line=c["l"]))

    def _subst(self, val: str | None, g: dict, grel: str, gidx: int, call: dict, rel: str, idx: int) -> str | None:
        if val is None or not has_marker(val):
            return val

        def rep(mt):
            name = mt.group(1)
            if name.startswith("~"):
                return mt.group(0)
            base, _, path = name.partition(".")
            arg = None
            params = g["params"]
            if base in params:
                i = params.index(base)
                arg = call["a"][i] if i < len(call["a"]) else None
                if arg is None and base in g["defaults"]:
                    v = self.ev(g["defaults"][base], grel, gidx)
                    return v if v is not None else mt.group(0)
            else:
                for i, p in enumerate(params):
                    if p.startswith("{") and base in p[1:-1].split(","):
                        a0 = call["a"][i] if i < len(call["a"]) else None
                        arg = _obj_get(a0, base) if a0 and a0.strip().startswith("{") else None
                        if arg is None and a0 and re.fullmatch(IDENT, a0.strip()):
                            arg = a0.strip() + "." + base
                        break
                else:
                    return mt.group(0)
            if arg is None:
                if path == "method":
                    return "GET"  # request(path) with no options: fetch's default
                return mt.group(0) if not path else (self.ev(g["defaults"].get(base, ""), grel, gidx) or mt.group(0))
            if path:
                a = arg.strip()
                if a.startswith("{"):
                    v = _obj_get(a, path)
                    if v is None:
                        spread = re.findall(rf"\.\.\.\s*({IDENT})", a)
                        for s in spread:
                            vv = self._ident(s, path, rel, idx, 0)
                            if vv is not None:
                                return vv
                        return "GET" if path == "method" else mt.group(0)
                    r = self.ev(v, rel, idx)
                    return r if r is not None else mt.group(0)
                if re.fullmatch(IDENT, a):
                    r = self._ident(a, path, rel, idx, 0)
                    return r if r is not None else mt.group(0)
                return mt.group(0)
            r = self.ev(arg, rel, idx)
            return r if r is not None else _marker("~" + _last_ident(arg))
        return re.sub(rf"{M0}([^{M0}]+){M0}", rep, val)

    # ---- the build
    def plugin_of(self, rel: str) -> str | None:
        cache = getattr(self, "_plugin_cache", None)
        if cache is None:
            cache = {}
            for r, fx in self.facts.items():
                if fx.get("plugin"):
                    pkg = self.res.package_of(r)
                    d = self.res.pkgs[pkg[0]][0] if pkg else os.path.dirname(r)
                    cache[d] = fx["plugin"]
            self._plugin_cache = cache
        best = None
        for d, pid in cache.items():
            if rel.startswith(d + "/") or d == "":
                if best is None or len(d) > len(best[0]):
                    best = (d, pid)
        return best[1] if best else None

    def classify_sides(self):
        for rel, fx in self.facts.items():
            if fx.get("css"):
                self.side[rel] = "style"
                continue
            pkg = self.res.package_of(rel)
            deps = {}
            if pkg:
                pj = pkg[1]
                for k in ("dependencies", "devDependencies", "peerDependencies"):
                    deps.update(pj.get(k) or {})
            server_pkg = any(d in deps for d in ("fastify", "express", "koa", "hono", "@nestjs/core"))
            client_pkg = any(d in deps for d in ("react", "react-dom", "preact", "vue", "svelte"))
            if fx["routes"] or fx.get("plugin_routes_fn") is not None or any(
                    s in ("fastify", "express", "koa", "hono") for s, _ in fx["imports"].values()):
                side = "server"
            elif fx["jsx"] or rel.endswith((".tsx", ".jsx")) or any(s in ("react", "react-dom", "react-dom/client") for s, _ in fx["imports"].values()):
                side = "client"
            elif server_pkg and not client_pkg:
                side = "server"
            elif client_pkg and not server_pkg:
                side = "client"
            else:
                side = "shared"
            self.side[rel] = side

    def find_conventions(self):
        """Prefixes a host gives each plugin: `prefix = \\`/plugins/${manifest.id}\\`` on the
        server, `routeBase: \\`/api/plugins/${manifest.id}\\`` on the client."""
        self.conventions: dict[str, str] = {}
        self.plugin_prefix: str | None = None
        rx = re.compile(r"(\w*(?:[Bb]ase|[Pp]refix|[Uu]rl|URL|Root|root))\s*[:=]\s*`([^`$]*)\$\{\s*[\w.]*\bid\s*\}([^`]*)`")
        for rel, fx in self.facts.items():
            if fx.get("css"):
                continue
            pool = [fx["consts"]] + [f["consts"] for f in fx["functions"]]
            texts = []
            for d in pool:
                for k, v in d.items():
                    texts.append(f"{k} = {v}")
            for f in fx["functions"]:
                for c in f["calls"]:
                    texts.extend(c["a"])
            for t in texts:
                for mt in rx.finditer(t):
                    key, pre, post = mt.group(1), mt.group(2), mt.group(3)
                    val = pre + "{id}" + post
                    if key == "prefix" and self.side.get(rel) == "server":
                        self.plugin_prefix = val
                    elif key not in ("prefix", "url", "path", "href") and not self.conventions.get(key):
                        self.conventions[key] = self._strip_api(val)

    def _strip_api(self, url: str) -> str:
        for p in self.api_prefixes:
            if url == p or url.startswith(p + "/"):
                return url[len(p):] or "/"
        return url

    def build(self):
        self.classify_sides()
        self.find_conventions()
        self.build_routes()
        self.build_calls()
        self.build_http()
        self.build_ws()
        self.build_pages()
        link_schema(self)
        return self

    # ---- server: routes and their prefixes
    def build_routes(self):
        mounts: dict[tuple[str, int], list[str]] = defaultdict(list)
        hooks: dict[tuple[str, int], list[str]] = defaultdict(list)
        decorates: dict[str, str] = {}
        for rel, fx in self.facts.items():
            if fx.get("css"):
                continue
            for r in fx["registers"]:
                tgt = self._target(rel, r.get("scope"), r.get("target"))
                if r["kind"] in ("register", "use"):
                    prefix = r.get("prefix")
                    if prefix is None and r.get("prefix_expr"):
                        pv = self.ev(r["prefix_expr"], rel, r.get("scope"))
                        if pv is None or has_marker(pv):
                            if self.plugin_prefix and "id" in r["prefix_expr"] + str(pv):
                                prefix = None  # handled by the plugin convention
                            else:
                                self.unresolved["endpoints"].append(
                                    {"what": f"register prefix {r['prefix_expr']}", "file": rel, "line": r["line"],
                                     "why": "computed prefix"})
                        else:
                            prefix = pv
                    if tgt:
                        mounts[tgt].append((prefix or "", (rel, r.get("scope"))))
                        src = self.fid(rel, r["scope"]) if r.get("scope") is not None else f"file:{rel}"
                        if src.startswith("file:"):
                            self.node(src, "file", rel, rel, 1)
                        self.edge(src, self.fid(*tgt), "registers", line=r["line"])
                elif r["kind"] == "addHook" and r.get("scope") is not None:
                    hooks[(rel, r["scope"])].append(r.get("name") or "hook")
                    if tgt:
                        self.edge(self.fid(rel, r["scope"]), self.fid(*tgt), "registers", line=r["line"])
                elif r["kind"] in ("decorate", "decorateRequest") and r.get("name"):
                    if tgt:
                        decorates[r["name"]] = self.fid(*tgt)
                        if r.get("scope") is not None:
                            self.edge(self.fid(rel, r["scope"]), self.fid(*tgt), "registers", line=r["line"])
        self.decorates = decorates

        def prefixes(rel: str, idx: int | None, seen=()) -> list[str]:
            """Every mount prefix of the plugin function (rel, idx)."""
            if idx is None:
                return [""]
            key = (rel, idx)
            if key in seen:
                return [""]
            out = []
            cur = idx
            while cur is not None:
                for pre, (prel, pscope) in mounts.get((rel, cur), []):
                    for up in prefixes(prel, pscope, seen + (key,)):
                        out.append(up + pre)
                if self.facts[rel].get("plugin_routes_fn") == cur and self.plugin_prefix:
                    pid = self.facts[rel].get("plugin")
                    out.append(self.plugin_prefix.replace("{id}", pid or "?"))
                if out:
                    return out
                cur = self.fn(rel, cur)["parent"]
            # an exported default plugin function registered from another file
            return [""]

        self.routes: list[dict] = []
        for rel, fx in self.facts.items():
            if fx.get("css") or self.side.get(rel) == "client":
                continue
            for r in fx["routes"]:
                path = r["path"]
                templated = False
                if path is None:
                    pv = self.ev(r["path_expr"], rel, r.get("scope"))
                    if pv is not None and pv.startswith("/") and has_marker(pv):
                        pv, templated = clean_url(pv), True  # `/x/${answer}`: one route per value
                    if pv is None or has_marker(pv):
                        self.unresolved["endpoints"].append({"what": f"{r['method']} {r['path_expr']}", "file": rel,
                                                             "line": r["line"], "why": "dynamic route path"})
                        continue
                    path = pv
                pres = prefixes(rel, r.get("scope")) or [""]
                handler = self._target(rel, r.get("scope"), r.get("handler"))
                mw = []
                cur = r.get("scope")
                while cur is not None:
                    mw += [f"{h} hook" for h in hooks.get((rel, cur), []) if h in REQUEST_HOOKS]
                    cur = self.fn(rel, cur)["parent"]
                opts = r.get("opts") or ""
                mw_fns = []
                for key in ("preHandler", "onRequest", "preValidation", "beforeHandler"):
                    mt = re.search(rf"{key}\s*:\s*(\[[^\]]*\]|[\w.]+)", opts)
                    if mt:
                        mw.append(f"{key}: {mt.group(1)}")
                        for name in re.findall(rf"{IDENT}(?:\.{IDENT})*", mt.group(1)):
                            t = self.callee_fn(rel, r.get("scope"), name)
                            if t and t[0] == "fn":
                                mw_fns.append(self.fid(t[1], t[2]))
                if handler and self.fn(*handler).get("auth"):
                    mw.append("inline auth check")
                elif handler:
                    for c in self.fn(*handler)["calls"]:
                        t = self.callee_fn(handler[0], handler[1], c["c"])
                        if t and t[0] == "fn" and self.fn(t[1], t[2]).get("auth"):
                            mw.append(f"auth via {c['c']}()")
                            break
                for pre in pres:
                    full = _join(pre, path)
                    epid = f"ep:{r['method']} {full}"
                    self.node(epid, "endpoint", f"{r['method']} {full}", rel, r["line"], method=r["method"],
                              path=full, middleware=sorted(set(mw)), templated=templated or None)
                    self.routes.append({"id": epid, "method": r["method"], "path": full, "segs": _segs(full)})
                    for m_id in mw_fns:
                        self.edge(epid, m_id, "middleware")
                    if handler:
                        hid = self.fid(*handler)
                        if self.nodes[hid]["name"].split(".")[-1] in (r["method"].lower(), "route", "all"):
                            self.nodes[hid]["label"] = f"{r['method']} {full} handler"
                        self.edge(epid, hid, "handled_by")
                    else:
                        self.unresolved["endpoints"].append({"what": f"{r['method']} {full}", "file": rel,
                                                             "line": r["line"], "why": f"handler not found: {(r.get('handler') or ['', '?'])[1]}"})

    def _target(self, rel: str, scope: int | None, t) -> tuple[str, int] | None:
        if not t:
            return None
        if t[0] == "fn":
            return (rel, t[1]) if t[1] is not None else None
        ref = t[1].strip()
        mt = re.fullmatch(rf"({IDENT}(?:\.{IDENT})*)", ref)
        if not mt:
            mt2 = re.match(r"\(?\s*await\s+import\(\s*['\"]([^'\"]+)['\"]\s*\)\s*\)?", ref)
            if mt2:
                tgt = self.res.resolve(rel, mt2.group(1))
                e = self.export_target(tgt, "default") if tgt else None
                return (e[1], e[2]) if e and e[0] == "fn" else None
            return None
        b = self.callee_fn(rel, scope, mt.group(1))
        if b and b[0] == "fn":
            return (b[1], b[2])
        b = self.resolve_name(rel, scope, mt.group(1).split(".")[0])
        if b and b[0] == "default_expr":
            return None
        return None

    # ---- call edges and sinks
    def build_calls(self):
        prop_bind: dict[tuple[str, int, str], list[str]] = defaultdict(list)
        self.prop_bind = prop_bind
        forwards = []
        # prop wiring from JSX: <Child onSend={handler}>
        for rel, fx in self.facts.items():
            if fx.get("css"):
                continue
            for idx, f in enumerate(fx["functions"]):
                for el in _walk(f.get("jsx") or []):
                    tag = el["tag"]
                    if not tag[:1].isupper() or not el["attrs"]:
                        continue
                    t = self.callee_fn(rel, idx, tag)
                    if not t or t[0] != "fn":
                        continue
                    for k, v in el["attrs"].items():
                        tgt = self._attr_fn(rel, idx, v)
                        if tgt:
                            prop_bind[(t[1], t[2], k)].append(tgt)
                            continue
                        # passed straight down: <SendInline act={act}> where act is our own prop
                        mt = re.fullmatch(rf"\s*({IDENT})\s*", v)
                        p = self.callee_fn(rel, idx, mt.group(1)) if mt else None
                        if p and p[0] == "prop" and p[2] is not None:
                            forwards.append(((t[1], t[2], k), (p[1], p[2], p[3])))
        for _ in range(6):  # props handed down several levels
            grew = False
            for child, parent in forwards:
                for x in prop_bind.get(parent, []):
                    if x not in prop_bind[child]:
                        prop_bind[child].append(x)
                        grew = True
            if not grew:
                break
        for rel, fx in self.facts.items():
            if fx.get("css"):
                continue
            side = self.side.get(rel)
            for c in fx.get("top_calls", []):
                t = self.callee_fn(rel, None, c["c"])
                if t and t[0] == "fn":
                    src = self.node(f"file:{rel}", "file", rel, rel, 1)
                    self.edge(src, self.fid(t[1], t[2]), "calls", line=c["l"])
            for idx, f in enumerate(fx["functions"]):
                me = self.fid(rel, idx)
                for c in f["calls"]:
                    callee = c["c"]
                    for a in (c.get("a") or [])[:5] + [x[1] for x in (c.get("ch") or []) if len(x) > 1 and x[1]]:
                        am = re.fullmatch(rf"\s*({IDENT})\s*", a)
                        if am and am.group(1) != callee:
                            ta = self.callee_fn(rel, idx, am.group(1))
                            if ta and ta[0] == "fn" and (ta[1], ta[2]) != (rel, idx):
                                self.edge(me, self.fid(ta[1], ta[2]), "refs", line=c["l"])
                    t = self.callee_fn(rel, idx, callee)
                    if t and t[0] == "fn":
                        if (t[1], t[2]) != (rel, idx):
                            self.edge(me, self.fid(t[1], t[2]), "calls", line=c["l"])
                        if WS_EMIT.match(callee.split(".")[-1]):
                            # rpc((id) => ({ type: 'voice:produce', ... })): the event is named here,
                            # even though the socket write happens inside the callee
                            sink = self.classify_sink(rel, idx, c, side)
                            if sink and sink[1] == "ws":
                                self.node(sink[0], "event", sink[2])
                                self.edge(me, sink[0], "emits", line=c["l"])
                        continue
                    if t and t[0] == "prop" and t[2] is not None:
                        targets = prop_bind.get((t[1], t[2], t[3]), [])
                        for tg in targets:
                            self.edge(me, tg, "prop", line=c["l"], prop=t[3])
                        if not targets:
                            self.unresolved_calls[f"prop {t[3]}"] += 1
                        continue
                    last = callee.split(".")[-1]
                    root = callee.split(".")[0]
                    if root in ("fastify", "app", "server", "instance", "this") and last in self.decorates_safe():
                        self.edge(me, self.decorates[last], "calls", line=c["l"], via="decorate")
                    sink = self.classify_sink(rel, idx, c, side)
                    if sink:
                        sid, kind, label = sink[:3]
                        self.node(sid, kind if kind != "ws" else "event", label)
                        self._edge_keys.discard((me, sid, "touches"))
                        self.edge(me, sid, "emits" if kind == "ws" else "touches", line=c["l"],
                                  op=sink[3] if len(sink) > 3 else None)
                        if sid.startswith("store:db:"):
                            for jid in self.joined_tables(c):
                                self.node(jid, "store", "db " + jid[9:])
                                self.edge(me, jid, "touches", line=c["l"], op="join")
                    elif not t and not callee.startswith("new ") and callee not in _BUILTINS \
                            and root not in _BUILTIN_ROOTS and not re.match(r"set[A-Z]", root):
                        b = self.resolve_name(rel, idx, root)
                        if b is None or (b[0] in ("lconst", "const", "destruct") and "." not in callee):
                            self.unresolved_calls[callee] += 1
                for ev, ln in f.get("ws_on") or []:
                    if fx.get("ws_file"):
                        wid = self.node(f"ws:{ev}", "event", f"ws:{ev}")
                        self.edge(wid, me, "handled_by", line=ln)

    def decorates_safe(self):
        return getattr(self, "decorates", {})

    def _attr_fn(self, rel: str, idx: int, v: str) -> str | None:
        if v.startswith("@fn:"):
            return self.fid(rel, int(v[4:]))
        mt = re.fullmatch(rf"\s*({IDENT}(?:\.{IDENT})*)\s*", v)
        if mt:
            t = self.callee_fn(rel, idx, mt.group(1))
            if t and t[0] == "fn":
                return self.fid(t[1], t[2])
        return None

    def joined_tables(self, c: dict) -> list[str]:
        """The other tables one query reads: .innerJoin(actors, ...) and SQL JOINs."""
        out = [mt.group(0) for meth, a in c.get("ch") or [] if meth.endswith("Join")
               and (mt := re.match(IDENT, (a or "").strip()))]
        out += re.findall(r"\bJOIN\s+([A-Za-z_]\w*)", c["a"][0]) if c["a"] else []
        return [f"store:db:{t}" for t in dict.fromkeys(out)]

    def classify_sink(self, rel: str, idx: int, c: dict, side: str | None):
        callee = c["c"]
        parts = callee.split(".")
        last, root = parts[-1], parts[0]
        roots = set(parts[:-1])
        args = c["a"]
        chain = c.get("ch") or []
        if side != "client" and (roots & DB_ROOTS or root in ("this",) and "db" in parts) and (last in DB_METHODS):
            table = None
            for meth, a in [(last, args[0] if args else "")] + chain:
                if meth in ("from", "insert", "update", "delete", "into", "table", "insertInto", "selectFrom", "deleteFrom", "updateTable"):
                    mt = re.match(rf"\s*({IDENT})", a or "")
                    if mt:
                        table = mt.group(1)
                        break
            if table is None and args:
                sqltext = args[0]
                # sql`${GOAL_SELECT} WHERE ...`: the query starts in a module constant
                for name in re.findall(r"\$\{\s*([A-Z_][A-Z0-9_]*)\s*\}", sqltext)[:2]:
                    sqltext += " " + str(self.facts[rel].get("consts", {}).get(name, ""))
                mt = re.search(r"\b(?:FROM|INTO|UPDATE|JOIN)\s+([A-Za-z_][\w.]*)", sqltext, re.I)
                if mt:
                    table = mt.group(1)
                if last == "execute":
                    om = re.search(r"\b(SELECT|INSERT|UPDATE|DELETE)\b", sqltext, re.I)
                    if om:
                        args = [sqltext] + list(args[1:])
            if table is None and len(parts) >= 3 and root in ("prisma",):
                table = parts[1]
            op = last
            if last == "execute" and args:
                mt = re.search(r"\b(SELECT|INSERT|UPDATE|DELETE)\b", args[0], re.I)
                op = mt.group(1).lower() if mt else "execute"
            what = table or "?"
            return (f"store:db:{what}", "store", f"db {what}" if table else "db (table unknown)", op)
        if last in FS_WRITE and (root in ("fs", "fsp", "promises") or "fs" in parts or callee == last):
            return ("store:file", "store", "file write")
        if WS_EMIT.match(last) and (last != "send" or re.search(r"\b(ws|socket|client|conn|connection|peer)\b", callee, re.I)):
            ev = None
            # socket.send(JSON.stringify(msg)) with msg = { type: 'voice:joined', ... } built above
            more = []
            for a in args:
                im = re.fullmatch(r"\s*(?:JSON\.stringify\(\s*)?([A-Za-z_$][\w$]*)\s*\)?\s*", a)
                if im:
                    cur = idx
                    while cur is not None:
                        g = self.fn(rel, cur)
                        if im.group(1) in (g.get("consts") or {}):
                            more.append(str(g["consts"][im.group(1)]))
                            break
                        cur = g.get("parent")
            for a in list(args) + more:
                mt = re.search(r"\btype\s*:\s*(['\"])([^'\"]+)\1", a)
                if mt and EVENT_SHAPE.match(mt.group(2)):
                    ev = mt.group(2)
                    break
            if ev:
                return (f"ws:{ev}", "ws", f"ws:{ev}")
            if last.startswith(("broadcast", "publish", "emit")):
                return (f"store:broadcast:{last}", "store", f"broadcast {last}()")
            return None
        if QUEUE.match(last) or (last == "add" and re.search(r"queue", callee, re.I)):
            return (f"store:queue:{last}", "store", f"queue {last}()")
        if side == "server" and (callee in ("fetch", "axios", "got") or (root in HTTP_LIBS and last in HTTP_VERBS)):
            host = None
            if args:
                mt = re.search(r"https?://([^/'\"`$]+)", args[0])
                host = mt.group(1) if mt else None
            return (f"store:http:{host or '?'}", "store", f"external http {host or '(dynamic URL)'}")
        if EXTERNAL.match(callee) or EXTERNAL.match(last):
            return (f"store:external:{last}", "store", f"external {last}()")
        return None

    # ---- client HTTP -> endpoints
    def build_http(self):
        resolved_sites: set = set()
        pending = []
        for rel, fx in self.facts.items():
            if fx.get("css") or self.side.get(rel) == "server":
                continue
            for idx in range(len(fx["functions"])):
                for s in self.summary(rel, idx):
                    pending.append((rel, idx, s))
        for rel, idx, s in pending:
            url, meth = s["url"], s["method"]
            okey = tuple(s["origin"])
            if url is None or meth is None:
                continue
            if leading_marker(url) or has_marker(meth):
                continue
            path = clean_url(url)
            ep = self.match_route(meth, path)
            me = self.fid(rel, idx)
            resolved_sites.add(okey)
            if ep:
                self.edge(me, ep, "hits", line=s.get("call_line") or s["line"], via=s["via"], url=path)
            else:
                self.unresolved["views"].append({"what": f"{meth} {path}", "file": rel,
                                                 "line": s.get("call_line") or s["line"],
                                                 "why": "no server route matches"})
        for rel, idx, s in pending:
            okey = tuple(s["origin"])
            if okey in resolved_sites or s["via"]:
                continue
            resolved_sites.add(okey)
            url = s["url"]
            self.unresolved["views"].append({"what": f"{s['method'] if s['method'] and not has_marker(s['method']) else '?'} "
                                                     f"{clean_url(url) if url else s['raw']}",
                                             "file": s["origin"][0], "line": s["origin"][1],
                                             "why": "URL never resolved (dynamic, or no caller fills it in)"})

    def match_route(self, meth: str, path: str) -> str | None:
        path = re.sub(r"^https?://[^/]+", "", path)
        path = path.split("?")[0].split("#")[0]
        cands = [path] + [path[len(p):] for p in self.api_prefixes if path.startswith(p + "/")]
        best = None
        for p in cands:
            segs = _segs(p)
            for r in self.routes:
                if r["method"] not in (meth, "ALL"):
                    continue
                score = _seg_match(segs, r["segs"])
                if score is not None and (best is None or score > best[0]):
                    best = (score, r["id"])
            if best:
                return best[1]
        return None

    # ---- websockets
    def build_ws(self):
        for nid, n in list(self.nodes.items()):
            if nid.startswith("ws:"):
                n["kind"] = "event"

    # ---- client: pages, components, elements, navigation
    def build_pages(self):
        self.pages: dict[str, dict] = {}
        comp_pages: dict[str, set] = defaultdict(set)
        for rel, fx in self.facts.items():
            if fx.get("css"):
                continue
            for r in fx["registries"]:
                comp = None
                if r["comp"][0] == "fn":
                    f = self.fn(rel, r["comp"][1])
                    comp = self.fid(rel, r["comp"][1])
                    # Component: (props) => createElement(PorchSlot, ...): the inner component
                    for el in _walk(f.get("jsx") or []):
                        t = self.callee_fn(rel, r["comp"][1], el["tag"]) if el["tag"][:1].isupper() else None
                        if t and t[0] == "fn":
                            comp = self.fid(t[1], t[2])
                            break
                else:
                    t = self.callee_fn(rel, r.get("scope"), r["comp"][1])
                    if t and t[0] == "fn":
                        comp = self.fid(t[1], t[2])
                kind = r["kind"] or "View"
                pid = f"page:{kind}:{r['id']}"
                plugin = self.plugin_of(rel) if self.side.get(rel) != "server" else None
                label = r.get("label") or r["id"]
                self.node(pid, "page", label, rel, r["line"], registry=kind, page_id=r["id"], plugin=plugin)
                self.pages[pid] = {"comp": comp}
                if comp:
                    self.edge(pid, comp, "renders")
                else:
                    self.unresolved["sitemap"].append({"what": f"{kind} {r['id']}", "file": rel, "line": r["line"],
                                                       "why": f"component not found: {r['comp'][1]}"})
            for r in fx.get("router") or []:
                t = self.resolve_name(rel, None, r["comp"])
                pid = f"page:route:{r['path'] or '/'}"
                self.node(pid, "page", r["path"] or "/", rel, r["line"], registry="route", page_id=r["path"])
                comp = None
                if t and t[0] == "fn":
                    comp = self.fid(t[1], t[2])
                    self.edge(pid, comp, "renders")
                self.pages[pid] = {"comp": comp}
            for c in fx.get("top_calls", []) + [c for f in fx["functions"] for c in f["calls"]]:
                arg = None
                if c["c"].endswith("render") and c["a"]:
                    arg = c["a"][0]
                for meth, a in c.get("ch") or []:
                    if meth == "render":
                        arg = a
                if arg and re.match(r"\s*\(?\s*<\s*([A-Z]\w*)", arg):
                    name = re.findall(r"<\s*([A-Z][\w.]*)", arg)
                    name = [n for n in name if n not in ("StrictMode", "React", "React.StrictMode")
                            and not n.endswith(("Provider", "Router", "Boundary"))]
                    if not name:
                        continue
                    t = self.resolve_name(rel, None, name[0])
                    if t and t[0] == "fn":
                        pid = "page:root:/"
                        comp = self.fid(t[1], t[2])
                        self.node(pid, "page", name[0], rel, c["l"], registry="root", page_id="/")
                        self.pages[pid] = {"comp": comp}
                        self.edge(pid, comp, "renders")
        # component tree: every component and the components it renders
        self.comp_children: dict[str, list] = {}
        for rel, fx in self.facts.items():
            if fx.get("css"):
                continue
            for idx, f in enumerate(fx["functions"]):
                if not f.get("jsx"):
                    continue
                me = self.fid(rel, idx)
                if f["name"][:1].isupper():
                    self.nodes[me]["component"] = True
                else:
                    self.nodes[me]["renders"] = True
                kids = []
                for el in _walk(f["jsx"]):
                    if el["tag"][:1].isupper() and el["tag"] != "Fragment":
                        t = self.callee_fn(rel, idx, el["tag"])
                        if t and t[0] == "fn":
                            cid = self.fid(t[1], t[2])
                            kids.append(cid)
                            self.edge(me, cid, "renders", line=el["line"])
                self.comp_children[me] = kids
        # which pages each component is on
        for pid, p in self.pages.items():
            if not p["comp"]:
                continue
            seen = set()
            dq = deque([p["comp"]])
            while dq:
                c = dq.popleft()
                if c in seen:
                    continue
                seen.add(c)
                comp_pages[c].add(pid)
                dq.extend(self.comp_children.get(c, []))
            p["reach"] = seen
        self.comp_pages = comp_pages
        # navigation edges
        page_by_id = defaultdict(list)
        for pid, n in ((k, self.nodes[k]) for k in self.pages):
            page_by_id[n.get("page_id")].append(pid)
        for rel, fx in self.facts.items():
            if fx.get("css") or self.side.get(rel) == "server":
                continue
            for idx, f in enumerate(fx["functions"]):
                comp_idx = self._comp_of(rel, idx)
                comp = self.fid(rel, comp_idx) if comp_idx is not None else None
                for c in f["calls"]:
                    last = c["c"].split(".")[-1]
                    if last in NAV_VIEW or (last in NAV_PATH and c["c"].split(".")[0] in ("navigate", "history", "router", "nav", "window", "location", last)):
                        if not c["a"]:
                            continue
                        target = self.ev(c["a"][0], rel, idx)
                        if target is None or has_marker(target):
                            self.unresolved["sitemap"].append({"what": f"{c['c']}({c['a'][0][:40]})", "file": rel,
                                                               "line": c["l"], "why": "navigation target is dynamic"})
                            continue
                        tgts = page_by_id.get(target) or [p for p in self.pages if self.nodes[p].get("registry") == "route"
                                                           and _seg_match(_segs(target), _segs(self.nodes[p]["page_id"] or "/")) is not None]
                        if not tgts:
                            continue
                        me = self.fid(rel, idx)
                        for t in tgts[:1]:
                            self.edge(me, t, "navigates", line=c["l"])
                            for src in comp_pages.get(comp, ()):
                                if src != t:
                                    self.edge(src, t, "navigates", line=c["l"], via=me)
                for el in _walk(f.get("jsx") or []):
                    for k in ("to", "href"):
                        v = el["attrs"].get(k)
                        if v and v.strip().strip("'\"").startswith("/") and not v.startswith("@fn:"):
                            target = v.strip().strip("'\"")
                            tgts = [p for p in self.pages if self.nodes[p].get("registry") == "route" and
                                    _seg_match(_segs(target), _segs(self.nodes[p]["page_id"] or "/")) is not None]
                            for t in tgts[:1]:
                                for src in comp_pages.get(comp, ()):
                                    self.edge(src, t, "navigates", line=el["line"])

    # ---- elements (for views and traces)
    def elements(self, comp_id: str) -> list[dict]:
        """The interactive elements a component renders directly: each with its handler fn ids."""
        n = self.nodes.get(comp_id)
        if not n or "_idx" not in n:
            return []
        rel, idx = n["file"], n["_idx"]
        out = []
        for el in _walk(self.fn(rel, idx).get("jsx") or []):
            hs = []
            for k, v in el["attrs"].items():
                if not k.startswith("on"):
                    continue
                t = self._attr_fn(rel, idx, v)
                if t:
                    hs.append((k, t))
                elif v and not v.startswith("@fn:"):
                    pass
            if hs:
                out.append({"tag": el["tag"], "line": el["line"], "text": el.get("text", ""), "handlers": hs,
                            "file": rel, "html": el["tag"][:1].islower(),
                            "label": el["attrs"].get("aria-label") or el["attrs"].get("title") or el.get("text", "")})
        return out

    def finish(self):
        # element nodes and their trigger edges, for the whole client
        for cid in list(self.comp_children):
            for el in self.elements(cid):
                if not el["html"]:
                    continue  # a component's on* props are wiring; its own elements carry the signal
                eid = f"el:{el['file']}:{el['line']}:{el['tag']}"
                label = el["label"].strip("'\" {}")[:30] if el["label"] else ""
                self.node(eid, "element", f"{el['tag']}" + (f" \"{label}\"" if label else ""), el["file"], el["line"],
                          owner=cid)
                self.edge(cid, eid, "contains")
                for k, h in el["handlers"]:
                    self.edge(eid, h, "triggers", attr=k)
        for c, ps in getattr(self, "comp_pages", {}).items():
            if c in self.nodes:
                self.nodes[c]["pages"] = sorted(ps)
        return self

    def to_json(self) -> dict:
        nodes = []
        for n in self.nodes.values():
            d = {k: v for k, v in n.items() if not k.startswith("_")}
            nodes.append(d)
        nodes.sort(key=lambda n: n["id"])
        edges = sorted(self.edges, key=lambda e: (e["from"], e["kind"], e["to"]))
        top_unres = sorted(self.unresolved_calls.items(), key=lambda kv: -kv[1])[:40]
        def dedupe(v):
            seen, out = set(), []
            for u in sorted(v, key=lambda u: (u["file"], u["line"], u["what"])):
                k = (u["file"], u["line"], u["what"])
                if k not in seen:
                    seen.add(k)
                    out.append(u)
            return out
        files = {}
        for rel, fx in self.facts.items():
            imps = set()
            for spec, _ in fx.get("imports", {}).values():
                t = self.res.resolve(rel, spec)
                if t:
                    imps.add(t)
            for spec in fx.get("side_imports", []) + fx.get("dyn_imports", []):
                t = self.res.resolve(rel, spec)
                if t:
                    imps.add(t)
            for spec, _, _ in fx.get("reexports", []):
                t = self.res.resolve(rel, spec)
                if t:
                    imps.add(t)
            files[rel] = {"side": self.side.get(rel), "plugin": self.plugin_of(rel) if "/plugins/" in "/" + rel else None,
                          "imports": sorted(imps)}
        return {"version": 1, "root": self.root.name, "nodes": nodes, "edges": edges, "files": files,
                "unresolved": {k: dedupe(v) for k, v in self.unresolved.items()},
                "unresolved_calls": {"count": sum(self.unresolved_calls.values()), "top": top_unres},
                **{k: v for k, v in (("compared", self.compared), ("shared", self.shared)) if v},
                "frameworks": FRAMEWORKS, "conventions": {"plugin_prefix": self.plugin_prefix, **self.conventions}}


# ---- small helpers ----------------------------------------------------------------

_BUILTINS = {"useState", "useEffect", "useMemo", "useRef", "useCallback", "useContext", "useReducer", "useLayoutEffect",
             "useId", "useTransition", "useDeferredValue", "useSyncExternalStore", "setTimeout", "clearTimeout",
             "setInterval", "clearInterval", "Number", "String", "Boolean", "Array", "Object", "Date", "Error",
             "Promise", "Math", "JSON", "parseInt", "parseFloat", "isNaN", "encodeURIComponent", "decodeURIComponent",
             "encodeURI", "require", "Symbol", "Map", "Set", "RegExp", "structuredClone", "queueMicrotask",
             "requestAnimationFrame", "cancelAnimationFrame", "alert", "confirm", "prompt", "createElement",
             "BigInt", "URL", "URLSearchParams", "TextEncoder", "TextDecoder", "Uint8Array", "fetch", "sql", "t"}
_BUILTIN_ROOTS = {"console", "Math", "JSON", "Object", "Array", "Promise", "Date", "Number", "String", "window",
                  "document", "localStorage", "sessionStorage", "navigator", "crypto", "Reflect", "process",
                  "reply", "request", "res", "req", "e", "event", "err", "error", "React", "Buffer", "path", "url",
                  "new"}


def _walk(els):
    for el in els:
        yield el
        yield from _walk(el["children"])


def _segs(path: str) -> list[str]:
    return [s for s in path.split("/") if s]


def _seg_match(a: list[str], b: list[str]) -> int | None:
    """a: a client path; b: a route pattern. A score (literal matches), or None."""
    if b and b[-1] == "*":
        if len(a) < len(b) - 1:
            return None
        b = b[:-1]
        a = a[:len(b)]
    if len(a) != len(b):
        return None
    score = 0
    for x, y in zip(a, b):
        if y.startswith(":") or x.startswith(":") or M0 in x:
            continue
        if x != y:
            return None
        score += 1
    return score


def _join(a: str, b: str) -> str:
    if not a:
        return b or "/"
    out = a.rstrip("/") + "/" + b.lstrip("/")
    return out.rstrip("/") or "/" if out != "/" else "/"


def _last_ident(expr: str) -> str:
    ids = re.findall(r"[A-Za-z_$][\w$]*", expr)
    ids = [i for i in ids if i not in ("encodeURIComponent", "String", "toString", "trim", "slug", "id")] or ids
    return ids[-1] if ids else "param"


def _balanced(s: str) -> bool:
    d = 0
    for c in s:
        if c in "([{":
            d += 1
        elif c in ")]}":
            d -= 1
            if d < 0:
                return False
    return d == 0


def _split_top(e: str, op: str) -> list[str]:
    parts = []
    d = 0
    q = None
    i = 0
    a = 0
    while i < len(e):
        c = e[i]
        if q:
            if c == "\\":
                i += 2
                continue
            if c == q:
                q = None
        elif c in "'\"`":
            q = c
        elif c in "([{":
            d += 1
        elif c in ")]}":
            d -= 1
        elif d == 0 and e.startswith(op, i) and not (op == "+" and (e[i + 1:i + 2] in "+=" or e[i - 1:i] == "+")):
            parts.append(e[a:i])
            i += len(op)
            a = i
            continue
        i += 1
    parts.append(e[a:])
    return [p.strip() for p in parts]


def _split_ternary(e: str):
    d = 0
    q = None
    qpos = None
    i = 0
    while i < len(e):
        c = e[i]
        if q:
            if c == "\\":
                i += 2
                continue
            if c == q:
                q = None
        elif c in "'\"`":
            q = c
        elif c in "([{":
            d += 1
        elif c in ")]}":
            d -= 1
        elif d == 0 and c == "?" and e[i + 1:i + 2] not in ("?", ".") and e[i - 1:i] != "?":
            if qpos is None:
                qpos = i
        elif d == 0 and c == ":" and qpos is not None:
            return e[:qpos], e[qpos + 1:i], e[i + 1:]
        i += 1
    return None


def _obj_get(obj: str | None, key: str) -> str | None:
    """The text of key's value in an object literal's text (first level)."""
    if not obj:
        return None
    o = obj.strip()
    if not o.startswith("{"):
        return None
    inner = o[1:-1] if o.endswith("}") else o[1:]
    for part in _split_top(inner, ","):
        mt = re.match(rf"(['\"]?)({IDENT})\1\s*:\s*(.*)$", part, re.S)
        if mt and mt.group(2) == key.split(".")[0]:
            v = mt.group(3)
            rest = key.split(".", 1)[1] if "." in key else ""
            return _obj_get(v, rest) if rest else v
        if part.strip() == key:
            return key  # shorthand {method}
    return None
