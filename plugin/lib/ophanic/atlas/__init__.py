"""ophanic atlas: a full-stack app as linked, zoomable Ophanic maps.

    sitemap -> pages -> elements -> endpoints -> handlers -> stores and broadcasts

`make()` builds it (facts cached per file, so `--update` is cheap), writes
atlas.json (the whole graph, with file:line on every node) and the drawings.
`Graph` (graph.py) answers questions; queries.py renders them.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from .build import ATLAS_JSON, build, read_facts
from .graph import Graph, render_trace

ATLAS_DIR = "atlas"


def atlas_dir(root: Path, explicit: Path | None = None, auto: bool = False) -> Path:
    """Where the atlas lives: --out; else layouts/atlas when it's there, when the project
    keeps its index in the repo, or when a person ran `ophanic atlas`; else the cache."""
    from ..library.auto import cache_dir, settings
    if explicit:
        return Path(explicit)
    cfg = settings(root)
    repo = Path(root) / cfg["dir"] / ATLAS_DIR
    if (repo / ATLAS_JSON).is_file() or cfg["mode"] == "repo" or not auto:
        return repo
    return cache_dir(root) / ATLAS_DIR


def find_atlas(start: Path, exact: bool = False) -> Path | None:
    """The atlas.json for the project around start (repo first, then the cache);
    exact: for start itself as the root, not the project around it."""
    from ..library.auto import cache_dir, project_root, settings
    root = Path(start) if exact else project_root(start)
    cfg = settings(root)
    for d in (Path(root) / cfg["dir"] / ATLAS_DIR, cache_dir(root) / ATLAS_DIR):
        if (d / ATLAS_JSON).is_file():
            return d / ATLAS_JSON
    return None


def make(root: Path, out: Path, update: bool = True, depth: int = 3, include_tests: bool = False,
         drawings: bool = True, orphans: bool = True) -> tuple[dict, dict]:
    """Build (or refresh) the atlas for root into out. Returns (atlas data, stats)."""
    t0 = time.perf_counter()
    atlas, stats = build(root, out, update=update, include_tests=False, depth=depth)
    data = atlas.to_json()
    if orphans:
        from .orphans import compute, git_dates
        extra = None
        if include_tests:
            allf, _ = read_facts(root, None, update=False, include_tests=True)
            extra = {k: v for k, v in allf.items() if k not in atlas.facts}
        t = time.perf_counter()
        data["orphans"] = compute(atlas, extra, git_dates(root))
        stats["orphans_s"] = round(time.perf_counter() - t, 3)
    data["stats"] = {k: v for k, v in stats.items()}
    out.mkdir(parents=True, exist_ok=True)
    (out / ATLAS_JSON).write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    from .cli import counts
    (out / "summary.json").write_text(json.dumps(counts(data)), encoding="utf-8")
    if drawings:
        from .render import write_drawings
        t = time.perf_counter()
        n, errors = write_drawings(Graph(data), out, Path(root).resolve().name, depth)
        stats.update(drawings=n, drawing_errors=errors, drawings_s=round(time.perf_counter() - t, 3))
    stats["total_s"] = round(time.perf_counter() - t0, 3)
    return data, stats
