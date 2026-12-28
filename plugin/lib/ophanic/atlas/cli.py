"""`ophanic atlas` and `ophanic query`: the command-line side of the atlas."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .build import ATLAS_JSON


def add_parsers(subparsers) -> None:
    at = subparsers.add_parser(
        "atlas",
        help="Map a full-stack app: sitemap, views, endpoints, call trees, as linked Ophanic drawings",
        description="ophanic atlas [ROOT] builds the atlas; ophanic atlas trace QUERY follows one signal end to end; "
                    "ophanic atlas query KIND ... asks it a question (same as `ophanic query`).",
    )
    at.add_argument("words", nargs="*", help="[ROOT] | trace QUERY | query KIND [ARGS]")
    at.add_argument("-o", "--out", type=Path, help="Output directory (default: layouts/atlas/, or the cache for hooks)")
    at.add_argument("--update", action="store_true", help="Re-read only the files changed since the last run (the default when a cache exists)")
    at.add_argument("--fresh", action="store_true", help="Re-read every file")
    at.add_argument("--depth", type=int, default=3, help="Call-tree depth in the drawings (default 3)")
    at.add_argument("--include-tests", action="store_true", help="Count tests, stories and scripts as references (orphans)")
    at.add_argument("--no-drawings", action="store_true", help="Only atlas.json")
    at.add_argument("--json", action="store_true", help="Machine output")
    at.add_argument("--full", action="store_true", help="trace: the whole call tree, not the folded one")
    at.add_argument("--confidence", choices=["high", "low"], help="query orphans: only this confidence")
    at.add_argument("--category", help="query orphans: only this category (endpoint, function, component, ...)")
    at.add_argument("--atlas", type=Path, help="atlas.json to read (default: found from the current directory)")
    at.add_argument("-q", "--quiet", action="store_true")

    qp = subparsers.add_parser(
        "query",
        help="Ask the atlas: impact, relations, who-calls, who-hits, what-does, path, orphans, dupes-flow, hotspots, layer-leaks",
    )
    qp.add_argument("kind", help="impact | relations | who-calls | who-hits | what-does | path | orphans | dupes-flow | hotspots | layer-leaks")
    qp.add_argument("args", nargs="*")
    qp.add_argument("--json", action="store_true")
    qp.add_argument("--confidence", choices=["high", "low"])
    qp.add_argument("--category")
    qp.add_argument("--atlas", type=Path)


def _load(args) -> tuple[object, Path] | None:
    from .graph import Graph
    from .hooks import _root_and_atlas
    p = getattr(args, "atlas", None) or _root_and_atlas(Path.cwd())[1]
    if not p or not Path(p).is_file():
        print("No atlas for this project yet: run `ophanic atlas` (or /ophanic:atlas) first.", file=sys.stderr)
        return None
    return Graph.load(p), Path(p)


def handle_query(args) -> int:
    from .queries import KINDS, run
    if args.kind not in KINDS:
        print(f"Unknown query {args.kind!r}: one of {', '.join(KINDS)}", file=sys.stderr)
        return 2
    if len(args.args) < KINDS[args.kind]:
        print(f"query {args.kind} needs {KINDS[args.kind]} argument(s)", file=sys.stderr)
        return 2
    loaded = _load(args)
    if not loaded:
        return 1
    g, _ = loaded
    data, text = run(g, args.kind, args.args, {"confidence": args.confidence, "category": args.category})
    if args.json:
        print(json.dumps(data, indent=1, ensure_ascii=False))
    else:
        print(text, end="" if text.endswith("\n") else "\n")
    return 1 if "error" in data else 0


def handle(args) -> int:
    words = list(args.words)
    if words and words[0] == "query":
        if len(words) < 2:
            print("atlas query KIND [ARGS]", file=sys.stderr)
            return 2
        ns = argparse.Namespace(kind=words[1], args=words[2:], json=args.json, confidence=args.confidence,
                                category=args.category, atlas=args.atlas)
        return handle_query(ns)
    if words and words[0] == "trace":
        from .graph import render_trace
        if len(words) < 2:
            print("atlas trace QUERY (a component, element text, function, or METHOD /path)", file=sys.stderr)
            return 2
        loaded = _load(args)
        if not loaded:
            return 1
        g, _ = loaded
        qtext = " ".join(words[1:])
        chains = g.trace(qtext)
        if args.json:
            print(json.dumps({"query": qtext, "chains": chains}, indent=1, ensure_ascii=False))
        else:
            print(render_trace(g, chains, qtext, full=args.full), end="")
        return 0 if chains else 1
    # build
    from . import atlas_dir, make
    from .hooks import atlas_root
    root = Path(words[0]).resolve() if words else atlas_root(Path.cwd())
    if not root.is_dir():
        print(f"Not a directory: {root}", file=sys.stderr)
        return 1
    out = atlas_dir(root, args.out)
    data, st = make(root, out, update=not args.fresh, depth=args.depth, include_tests=args.include_tests,
                    drawings=not args.no_drawings)
    if args.json:
        print(json.dumps({"out": str(out), "stats": st, "counts": counts(data)}, indent=1))
        return 0
    if not args.quiet:
        print(summary(data, st, out))
    return 0


def counts(data: dict) -> dict:
    from collections import Counter
    c = Counter(n["kind"] for n in data["nodes"])
    comps = sum(1 for n in data["nodes"] if n.get("component"))
    els = c.get("element", 0)
    return {"pages": c.get("page", 0), "components": comps, "elements": els, "endpoints": c.get("endpoint", 0),
            "functions": c.get("function", 0) - comps, "stores": c.get("store", 0), "tables": sum(1 for n in data["nodes"] if "columns" in n), "ws_events": c.get("event", 0),
            "edges": len(data["edges"]),
            "hits": sum(1 for e in data["edges"] if e["kind"] == "hits"),
            "unresolved": {k: len(v) for k, v in data["unresolved"].items()},
            "unresolved_calls": data.get("unresolved_calls", {}).get("count", 0),
            "orphans": len(data.get("orphans") or []),
            "orphans_high": sum(1 for o in data.get("orphans") or [] if o["confidence"] == "high")}


def summary(data: dict, st: dict, out: Path) -> str:
    import os
    c = counts(data)
    rel = os.path.relpath(out, Path.cwd())
    lines = [
        f"Atlas of {data.get('root')}: {c['pages']} pages · {c['components']} components · {c['elements']} interactive elements · "
        f"{c['endpoints']} endpoints · {c['functions']} functions · {c['stores']} stores · {c['ws_events']} ws events",
        f"  {c['hits']} client→endpoint links; unresolved: sitemap {c['unresolved']['sitemap']}, views {c['unresolved']['views']}, "
        f"endpoints {c['unresolved']['endpoints']}; {c['unresolved_calls']} calls to names it couldn't follow",
        f"  orphans: {c['orphans']} ({c['orphans_high']} high confidence): `ophanic query orphans`",
        f"  {st.get('files')} files ({st.get('read')} read, {st.get('cached')} cached) in {st.get('total_s')}s → "
        f"{rel}/ ({st.get('drawings', 0)} drawings; start at sitemap.oph)",
    ]
    if st.get("drawing_errors"):
        lines.append("  drawing errors: " + "; ".join(st["drawing_errors"][:3]))
    return "\n".join(lines)
