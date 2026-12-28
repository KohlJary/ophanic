"""Tables and how they hang together: the data half of the atlas.

Read from source, never from a database: Drizzle table declarations
(`pgTable('x', {...})` with `.references(() => y.id, { onDelete })` and
table-level `foreignKey(...)`), and SQL inside JS strings (`CREATE TABLE`,
`ALTER TABLE ... ADD COLUMN/CONSTRAINT ... REFERENCES`).

    extract_schema   one file's tables and column comparisons (plain JSON facts)
    link_schema      puts them in the atlas: `store:db:x` nodes gain columns, and
                     child ──references──▸ parent edges carry the delete rule
    fallout          what deleting a row of a table does to every other table
    undeclared       columns that act like foreign keys but aren't declared
"""
from __future__ import annotations

import re
from collections import defaultdict, deque

ID = r"[A-Za-z_$][\w$]*"
_TABLE = re.compile(rf"(?:^|[^\w$.])({ID})\s*(?::[^=;\n]*)?=\s*(?:{ID}\s*\.\s*)?(\w*[tT]able)\s*\(")
_COL_CMP = re.compile(rf"\beq\(\s*({ID})\.({ID})\s*,\s*({ID})\.({ID})\s*,?\s*\)")
_COL_VAL = re.compile(rf"\beq\(\s*({ID})\.({ID})\s*,\s*({ID}(?:\??\.{ID})*)\s*,?\s*\)")
_ALIAS = re.compile(rf"(?:const|let)\s+({ID})\s*=\s*alias\w*\(\s*({ID})\s*,")
_REF = re.compile(rf"\.\s*references\s*\(\s*\(\s*\)\s*(?::\s*{ID}\s*)?=>\s*({ID})\s*\.\s*({ID})")
_ACTION = re.compile(r"\bonDelete\s*:\s*['\"]([a-z ]+)['\"]")
_ACTION_CALL = re.compile(r"\.\s*onDelete\s*\(\s*['\"]([a-z ]+)['\"]")
_SQL_TABLE = re.compile(r"\bCREATE\s+(?:UNLOGGED\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([\"\w.]+)\s*\(", re.I)
_SQL_ALTER = re.compile(r"\bALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?([\"\w.]+)\s+([^;`]+)", re.I)
_SQL_REF = re.compile(r"\bREFERENCES\s+([\"\w.]+)\s*(?:\(\s*([\"\w]+)[^)]*\))?([^,]*)", re.I)
_SQL_DEL = re.compile(r"\bON\s+DELETE\s+(CASCADE|SET\s+NULL|SET\s+DEFAULT|RESTRICT|NO\s+ACTION)", re.I)
_SQL_FK = re.compile(r"\bFOREIGN\s+KEY\s*\(\s*([\"\w]+)[^)]*\)", re.I)
_NOT_COLUMN = {"primary", "unique", "constraint", "check", "foreign", "exclude", "like"}
NO_ACTION = "no action"


def _bare(name: str) -> str:
    return name.replace('"', "").split(".")[-1]


def _sql_delete(tail: str) -> str:
    mt = _SQL_DEL.search(tail)
    return " ".join(mt.group(1).lower().split()) if mt else NO_ACTION


def _sql_ref(part: str) -> dict | None:
    mt = _SQL_REF.search(part)
    if not mt:
        return None
    return {"table": _bare(mt.group(1)), "col": _bare(mt.group(2) or "id"), "del": _sql_delete(mt.group(3))}


def _sql_split(body: str) -> list[tuple[int, str]]:
    out, depth, a, quote = [], 0, 0, False
    for i, c in enumerate(body):
        if c == "'":
            quote = not quote
        elif quote:
            continue
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif c == "," and depth == 0:
            out.append((a, body[a:i]))
            a = i + 1
    out.append((a, body[a:]))
    return out


def _sql_body(text: str, start: int) -> str:
    depth, quote = 1, False
    for i in range(start, len(text)):
        c = text[i]
        if c == "'":
            quote = not quote
        elif c == "`":
            return text[start:i]
        elif not quote:
            depth += (c == "(") - (c == ")")
            if not depth:
                return text[start:i]
    return text[start:]


def _sql_column(part: str, line: int) -> dict | None:
    mt = re.match(r"\s*\"?(\w+)\"?\s+([A-Za-z]\w*)", part)
    if not mt or mt.group(1).lower() in _NOT_COLUMN:
        return None
    col = {"key": mt.group(1), "name": mt.group(1), "type": mt.group(2).lower(), "l": line}
    if re.search(r"\bPRIMARY\s+KEY\b", part, re.I):
        col["pk"] = True
    if col.get("pk") or re.search(r"\bNOT\s+NULL\b", part, re.I):
        col["req"] = True
    if re.search(r"\bUNIQUE\b", part, re.I):
        col["uniq"] = True
    ref = _sql_ref(part)
    if ref:
        col["ref"] = ref
    return col


def _sql_tables(text: str, line) -> tuple[list[dict], list[dict]]:
    # comments out, length kept, so line numbers hold
    text = re.sub(r"--[^\n`]*", lambda mt: " " * len(mt.group(0)), text)
    tables, alters = [], []
    for mt in _SQL_TABLE.finditer(text):
        t = {"var": None, "name": _bare(mt.group(1)), "l": line(mt.start()), "cols": []}
        for off, part in _sql_split(_sql_body(text, mt.end())):
            at = line(mt.end() + off + len(part) - len(part.lstrip()))
            col = _sql_column(part, at)
            if col:
                t["cols"].append(col)
                continue
            fk, ref = _SQL_FK.search(part), _sql_ref(part)
            if fk and ref:
                for c in t["cols"]:
                    if c["name"] == _bare(fk.group(1)):
                        c["ref"] = ref
        tables.append(t)
    for mt in _SQL_ALTER.finditer(text):
        for off, part in _sql_split(mt.group(2)):
            at = line(mt.start(2) + off + len(part) - len(part.lstrip()))
            add = re.match(r"\s*ADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?(.*)", part, re.I | re.S)
            if not add:
                continue
            col = _sql_column(add.group(1), at)
            if col:
                alters.append({"table": _bare(mt.group(1)), "col": col})
                continue
            fk, ref = _SQL_FK.search(part), _sql_ref(part)
            if fk and ref:
                alters.append({"table": _bare(mt.group(1)), "fk": _bare(fk.group(1)), "ref": ref})
    return tables, alters


def extract_schema(text: str, m: str, line, match, split_top) -> dict:
    """{tables, alters, eqs, aliases} for one file; empty keys are left out."""
    tables = []
    for mt in _TABLE.finditer(m):
        o = mt.end() - 1
        close = match(m, o)
        args = split_top(m, o + 1, close)
        if len(args) < 2:
            continue
        nm = re.fullmatch(r"\s*(['\"`])([\w.]+)\1\s*", text[args[0][0]:args[0][1]])
        brace = m.find("{", *args[1])
        if not nm or brace < 0:
            continue
        t = {"var": mt.group(1), "name": nm.group(2), "l": line(mt.start(1)), "cols": []}
        for a, b in split_top(m, brace + 1, match(m, brace)):
            km = re.match(rf"\s*({ID})\s*:\s*({ID})\s*\(", m[a:b])
            if not km:
                continue
            code, raw = m[a:b], text[a:b]
            dbn = re.match(r"\s*(['\"])(\w+)\1", raw[km.end():])
            col = {"key": km.group(1), "name": dbn.group(2) if dbn else km.group(1), "type": km.group(2),
                   "l": line(a + km.start(1))}
            if ".primaryKey(" in code:
                col["pk"] = True
            if col.get("pk") or ".notNull(" in code:
                col["req"] = True
            if ".unique(" in code:
                col["uniq"] = True
            rm = _REF.search(code)
            if rm:
                am = _ACTION.search(raw, rm.end())
                col["ref"] = {"var": rm.group(1), "col": rm.group(2), "del": am.group(1) if am else NO_ACTION}
            t["cols"].append(col)
        # foreignKey({ columns: [t.a], foreignColumns: [x.id] }).onDelete('cascade')
        for a, b in args[2:]:
            for fm in re.finditer(r"\bforeignKey\s*\(", m[a:b]):
                e = match(m, a + fm.end() - 1)
                body = m[a + fm.end():e]
                own = re.search(rf"\bcolumns\s*:\s*\[\s*{ID}\s*\.\s*({ID})", body)
                far = re.search(rf"\bforeignColumns\s*:\s*\[\s*({ID})\s*\.\s*({ID})", body)
                if own and far:
                    am = _ACTION_CALL.match(text, e + 1) or re.match(r"\s*" + _ACTION_CALL.pattern, text[e + 1:e + 80])
                    for c in t["cols"]:
                        if c["key"] == own.group(1):
                            c["ref"] = {"var": far.group(1), "col": far.group(2),
                                        "del": am.group(1) if am else NO_ACTION}
        if t["cols"]:
            tables.append(t)
    out: dict = {"tables": tables}
    if re.search(r"\b(?:CREATE|ALTER)\s+(?:UNLOGGED\s+)?TABLE\b", text, re.I):
        st, out["alters"] = _sql_tables(text, line)
        out["tables"] = tables + st
    out["eqs"] = [[*mt.groups(), line(mt.start())] for mt in _COL_CMP.finditer(m)]
    out["vals"] = [[*mt.groups(), line(mt.start())] for mt in _COL_VAL.finditer(m)]
    out["aliases"] = {mt.group(1): mt.group(2) for mt in _ALIAS.finditer(m)}
    return {k: v for k, v in out.items() if v}


# ---- linking ----------------------------------------------------------------------

def link_schema(atlas) -> None:
    """Columns onto the table nodes, and a references edge for every declared key."""
    facts = atlas.facts
    by_var: dict[tuple[str, str], str] = {}
    by_name: dict[str, str] = {}
    tables: dict[str, dict] = {}
    # a table declared in code owns its name; SQL for the same table only fills gaps
    decl = [(rel, t) for rel, fx in facts.items() for t in (fx.get("schema") or {}).get("tables", [])]
    for rel, t in sorted(decl, key=lambda x: (x[1]["var"] is None, x[0], x[1]["l"])):
        label = t["var"] or t["name"]
        if t["name"] in by_name:
            if t["var"]:
                by_var[(rel, t["var"])] = by_name[t["name"]]
            continue
        tid = f"store:db:{label}"
        if tid in tables:
            tid += f"@{rel}"
        by_name[t["name"]] = tid
        if t["var"]:
            by_var[(rel, t["var"])] = tid
        tables[tid] = {"rel": rel, "label": label, "name": t["name"], "l": t["l"],
                       "cols": [dict(c, file=rel) for c in t["cols"]]}
    if not tables:
        return
    for rel, fx in facts.items():
        for al in (fx.get("schema") or {}).get("alters", []):
            t = tables.get(by_name.get(al["table"], ""))
            if not t:
                continue
            if "col" in al:
                if not any(c["name"] == al["col"]["name"] for c in t["cols"]):
                    t["cols"].append(dict(al["col"], file=rel))
            else:
                for c in t["cols"]:
                    if c["name"] == al["fk"]:
                        c.setdefault("ref", al["ref"])

    def resolve(rel: str, var: str) -> str | None:
        var = ((facts[rel].get("schema") or {}).get("aliases") or {}).get(var, var)
        if (rel, var) in by_var:
            return by_var[(rel, var)]
        r = atlas.module_name(rel, var)
        return by_var.get((r[1], r[2])) if r and r[0] == "const" else None

    def column(tid: str, key: str) -> dict | None:
        return next((c for c in tables[tid]["cols"] if key in (c["key"], c["name"])), None)

    _merge_stores(atlas, by_name, tables)
    for tid, t in tables.items():
        atlas.node(tid, "store", f"db {t['label']}")
        atlas.nodes[tid].update(file=t["rel"], line=t["l"], table=t["name"])
    for tid, t in tables.items():
        for c in t["cols"]:
            ref = c.pop("ref", None)
            if not ref:
                continue
            to = resolve(c["file"], ref["var"]) if "var" in ref else by_name.get(ref["table"])
            if not to:
                atlas.unresolved.setdefault("relations", []).append(
                    {"file": c["file"], "line": c["l"], "what": f"{t['label']}.{c['key']}",
                     "why": f"references {ref.get('var') or ref.get('table')}, a table the atlas can't find"})
                c["fk"] = "?"
                continue
            far = column(to, ref["col"])
            c["fk"] = f"{tables[to]['label']}.{far['key'] if far else ref['col']}"
            atlas._edge_keys.discard((tid, to, "references"))  # two keys to one table are two relations
            atlas.edge(tid, to, "references", col=c["key"], to_col=far["key"] if far else ref["col"],
                       on_delete=ref["del"], required=c.get("req"), file=c["file"], line=c["l"])

    # columns compared in queries: the evidence for undeclared relations
    seen: dict[tuple, list] = defaultdict(list)
    for rel, fx in facts.items():
        for a, ak, b, bk, ln in (fx.get("schema") or {}).get("eqs", []):
            ta, tb = resolve(rel, a), resolve(rel, b)
            if ta and tb and column(ta, ak) and column(tb, bk):
                seen[(ta, column(ta, ak)["key"], tb, column(tb, bk)["key"])].append(f"{rel}:{ln}")
            # eq(objects.id, note.context): `note` is a row in hand, and only one table has a loose `context`
            elif bool(ta) != bool(tb):
                tid, key, loose = (ta, ak, bk) if ta else (tb, bk, ak)
                own = [(t, c) for t in tables for c in tables[t]["cols"] if c["key"] == loose]
                far = column(tid, key)
                if far and (far.get("pk") or far.get("uniq")) and len(own) == 1 and not own[0][1].get("fk"):
                    seen[(own[0][0], loose, tid, far["key"])].append(f"{rel}:{ln}")
    # eq(objects.id, channelId) here and eq(objects.context, channelId) there, in one file: the same value
    same: dict[tuple, list] = defaultdict(list)
    for rel, fx in facts.items():
        held: dict[str, list] = defaultdict(list)
        for a, ak, val, ln in (fx.get("schema") or {}).get("vals", []):
            ta = resolve(rel, a)
            c = column(ta, ak) if ta else None
            if c and val != "id" and not resolve(rel, val.split(".")[0]):
                held[val].append((ta, c, ln))
        for uses in held.values():
            for ta, c, ln in uses:
                if c.get("pk") or c.get("fk") or c["type"] != "uuid":
                    continue
                for tb, d, _ in uses:
                    if d.get("pk") and (ta, c["key"], tb, d["key"]) not in seen:
                        same[(ta, c["key"], tb, d["key"])].append(f"{rel}:{ln}")
    atlas.shared = [{"a": a, "a_col": ak, "b": b, "b_col": bk, "at": sorted(set(at))}
                    for (a, ak, b, bk), at in sorted(same.items())]
    for tid, t in tables.items():
        atlas.nodes[tid]["columns"] = [
            {k: v for k, v in c.items() if k != "file" or v != t["rel"]} for c in t["cols"]]
    atlas.compared = [{"a": a, "a_col": ak, "b": b, "b_col": bk, "at": at} for (a, ak, b, bk), at in sorted(seen.items())]


def _merge_stores(atlas, by_name: dict[str, str], tables: dict) -> None:
    """Raw SQL says collection_items where Drizzle says collectionItems: one table, one node."""
    moved = {f"store:db:{name}": tid for name, tid in by_name.items()
             if f"store:db:{name}" != tid and f"store:db:{name}" not in tables}
    if not any(old in atlas.nodes for old in moved):
        return
    for old in moved:
        atlas.nodes.pop(old, None)
    for e in atlas.edges:
        if e["to"] in moved:
            e["to"] = moved[e["to"]]


# ---- questions ----------------------------------------------------------------------

def split_column(g, query: str) -> tuple[str | None, str | None]:
    """`invites`, `invites.serverId`, `db invites`, `server_id` spellings -> (table node, column key)."""
    q = query.strip().removeprefix("db ").strip()
    head, _, col = q.partition(".")
    for want in ((q, None), (head, col or None)):
        for nid, n in g.nodes.items():
            if "columns" in n and want[0] in (nid, n["name"][3:], n.get("table")):
                if not want[1]:
                    return nid, None
                c = next((c for c in n["columns"] if want[1] in (c["key"], c["name"])), None)
                return (nid, c["key"]) if c else (None, None)
    return None, None


def fallout(g, tid: str, col: str | None = None) -> dict:
    """What deleting a row of tid does, table by table, following declared keys.

    cascade: rows that die (with the chain that kills them)
    nulled:  columns emptied
    blocked: keys with no delete rule (or restrict): the delete fails while such rows exist
             (may_clear: unless those same rows die by another key)
    """
    dead = {tid: (0, None)}
    out = {"cascade": [], "nulled": [], "blocked": []}
    dq = deque([tid])
    while dq:
        cur = dq.popleft()
        for e in sorted(g.inc.get(cur, []), key=lambda e: (e["from"], e.get("col", ""))):
            if e["kind"] != "references" or (cur == tid and col and e["to_col"] != col):
                continue
            rec = {"table": e["from"], "col": e["col"], "to": cur, "to_col": e["to_col"], "rule": e["on_delete"],
                   "where": f"{e['file']}:{e['line']}", "depth": dead[cur][0] + 1}
            if e["on_delete"] == "cascade":
                out["cascade"].append(rec)
                if e["from"] not in dead:
                    dead[e["from"]] = (dead[cur][0] + 1, cur)
                    dq.append(e["from"])
            elif e["on_delete"] in ("set null", "set default"):
                out["nulled"].append(rec)
            else:
                out["blocked"].append(rec)
    # a no-action key is checked once the whole delete is done, so a row that dies by another key doesn't block
    for r in out["blocked"]:
        r["may_clear"] = r["rule"] == NO_ACTION and r["table"] in dead and r["table"] != tid
    out["dead"] = [t for t in dead if t != tid]
    return out


_IDISH = re.compile(r"^(.+?)(?:_id|Id|_uuid|Uuid|_uri|Uri)$")


def _singular(s: str) -> str:
    s = s.replace("_", "").lower()
    return s[:-3] + "y" if s.endswith("ies") else s[:-1] if s.endswith("s") and not s.endswith("ss") else s


def undeclared(g) -> list[dict]:
    """Columns that act like foreign keys with no key declared, each with why we think so.

    compared  code compares it with another table's id or unique column (strong)
    shared    one file looks up both by the same value (medium)
    named     its name is another table's name (weak)
    unknown   it's shaped like an id and nothing says what it points at
    """
    tabs = {nid: n for nid, n in g.nodes.items() if "columns" in n}
    names = defaultdict(set)
    for nid, n in tabs.items():
        names[_singular(n["table"])].add(nid)
        names[_singular(n["name"][3:])].add(nid)
    cols = {(nid, c["key"]): c for nid, n in tabs.items() for c in n["columns"]}
    hits, same = defaultdict(list), defaultdict(list)
    for r in g.data.get("shared", []):
        same[(r["a"], r["a_col"])].append((r["b"], r["b_col"], r["at"]))
    for r in g.data.get("compared", []):
        for a, ak, b, bk in ((r["a"], r["a_col"], r["b"], r["b_col"]), (r["b"], r["b_col"], r["a"], r["a_col"])):
            near, far = cols.get((a, ak)), cols.get((b, bk))
            if near and far and not near.get("fk") and not near.get("pk") and (far.get("pk") or far.get("uniq")):
                hits[(a, ak)].append((b, bk, r["at"]))
    out = []
    for (nid, key), c in sorted(cols.items()):
        if c.get("fk") or c.get("pk"):
            continue
        base = {"table": nid, "col": key, "where": f"{c.get('file') or tabs[nid]['file']}:{c['l']}"}
        if (nid, key) in hits:
            for b, bk, at in hits[(nid, key)]:
                out.append(base | {"to": b, "to_col": bk, "why": "compared", "at": at})
            continue
        if (nid, key) in same:
            for b, bk, at in same[(nid, key)]:
                out.append(base | {"to": b, "to_col": bk, "why": "shared", "at": at})
            continue
        mt = _IDISH.match(key)
        named = mt and not key.lower().endswith("uri") and c["type"] not in ("integer", "boolean", "jsonb")
        if not named and c["type"] != "uuid":  # a uuid that isn't the row's own id points somewhere
            continue
        stem = _singular(mt.group(1) if mt else key)
        target = names.get(stem)
        if stem == "parent":
            out.append(base | {"to": nid, "to_col": "id", "why": "named", "at": []})
        elif target and len(target) == 1:
            out.append(base | {"to": next(iter(target)), "to_col": "id", "why": "named", "at": []})
        else:
            out.append(base | {"to": None, "to_col": None, "why": "unknown", "at": []})
    return out
