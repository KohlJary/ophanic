"""Walk a project, read facts per file (cached by mtime and size), link them.

The facts cache lives next to the atlas (`facts.json`), so `atlas --update`
re-reads only the files that changed since the last run; linking always runs
over everything (it's the cheap part).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from ..library.core import IGNORE_DIRS, STORY_DIRS, STORY_FILE, TEST_DIRS, TEST_FILE
from .facts import FACTS_VERSION, extract, extract_css
from .link import Atlas

EXTS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".css")
MAX_BYTES = 600_000
FACTS_FILE = "facts.json"
ATLAS_JSON = "atlas.json"


def source_files(root: Path, include_tests: bool = False) -> list[Path]:
    skip = set(IGNORE_DIRS) | {"e2e", "benchmark-results", "test-results", "playwright-report"}
    skip.discard("public")
    skip.add("public")
    if not include_tests:
        skip |= TEST_DIRS | STORY_DIRS
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in skip and not d.startswith(".") and d != "src-tauri")
        for f in sorted(filenames):
            if not f.endswith(EXTS) or f.endswith((".d.ts", ".min.js", ".min.css")):
                continue
            if not include_tests and (TEST_FILE.search(f) or STORY_FILE.search(f)):
                continue
            if f.startswith(("vite.config", "vitest.config", "eslint.config", "playwright", "drizzle.config",
                             "tailwind.config", "postcss.config", "jest.config", "webpack.config")):
                continue
            out.append(Path(dirpath) / f)
    return out


def load_facts(out: Path) -> dict:
    try:
        data = json.loads((out / FACTS_FILE).read_text(encoding="utf-8"))
        if data.get("v") == FACTS_VERSION:
            return data
    except (OSError, ValueError):
        pass
    return {"v": FACTS_VERSION, "files": {}}


def read_facts(root: Path, out: Path | None, update: bool = True, include_tests: bool = False) -> tuple[dict, dict]:
    """(facts by rel path, stats). With update, unchanged files come from the cache."""
    cache = load_facts(out) if (out and update) else {"v": FACTS_VERSION, "files": {}}
    files = source_files(root, include_tests)
    new: dict[str, dict] = {}
    stats = {"files": len(files), "read": 0, "cached": 0}
    for p in files:
        try:
            st = p.stat()
        except OSError:
            continue
        if st.st_size > MAX_BYTES:
            continue
        rel = p.relative_to(root).as_posix()
        stamp = [st.st_mtime_ns, st.st_size]
        hit = cache["files"].get(rel)
        if hit and hit.get("stamp") == stamp:
            new[rel] = hit
            stats["cached"] += 1
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        fx = extract_css(rel, text) if rel.endswith(".css") else extract(rel, text)
        fx["stamp"] = stamp
        new[rel] = fx
        stats["read"] += 1
    if out:
        out.mkdir(parents=True, exist_ok=True)
        (out / FACTS_FILE).write_text(json.dumps({"v": FACTS_VERSION, "files": new}, separators=(",", ":")),
                                      encoding="utf-8")
    return new, stats


def build(root: Path, out: Path | None = None, update: bool = True, include_tests: bool = False,
          depth: int = 3, api_prefixes=("/api",)) -> tuple[Atlas, dict]:
    t0 = time.perf_counter()
    facts, stats = read_facts(root, out, update, include_tests)
    t1 = time.perf_counter()
    # linking mutates private caches in facts; give it a copy-free view but strip them before saving
    atlas = Atlas(root, facts, api_prefixes=api_prefixes, depth=depth).build().finish()
    t2 = time.perf_counter()
    for fx in facts.values():
        for k in ("_top", "_kids"):
            fx.pop(k, None)
    stats.update(read_s=round(t1 - t0, 3), link_s=round(t2 - t1, 3))
    return atlas, stats
