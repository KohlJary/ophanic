"""The component library: scan a codebase, write and read the index, match names.

Scanners are pluggable by file extension (SCANNERS); React is the first.
Output is deterministic (sorted, no timestamps) so a refresh with nothing
changed rewrites nothing, and a library kept in git never dirties the tree.
"""
from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from typing import Callable, Iterable

from .model import Component

IGNORE_DIRS = {"node_modules", "dist", "build", "out", ".next", ".nuxt", ".svelte-kit", "coverage",
               "storybook-static", "vendor", ".git", ".turbo", ".cache", ".parcel-cache", ".vite",
               "public", "static", ".output", "target", "__pycache__", ".venv", "venv"}
TEST_DIRS = {"__tests__", "__mocks__", "test", "tests", "e2e", "cypress", "playwright", "__fixtures__", "fixtures"}
STORY_DIRS = {"stories", ".storybook", "__stories__"}
TEST_FILE = re.compile(r"\.(test|spec|e2e|cy)\.[jt]sx?$")
STORY_FILE = re.compile(r"\.(stories|story)\.[jt]sx?$")
MAX_BYTES = 400_000

LIBRARY_JSON = "library.json"
LIBRARY_MD = "library.md"
LIBRARY_OPH = "library.oph"
DUPES_MD = "library-dupes.md"
FORMAT_VERSION = 1


def _react_scan(project, path, rel, text=None):
    from .react import scan_file
    return scan_file(project, path, rel, text)


# extension -> scanner(project, path, rel, text=None) -> list[Component]
SCANNERS: dict[str, Callable] = {".tsx": _react_scan, ".jsx": _react_scan, ".js": _react_scan}


def walk(root: Path, exts: Iterable[str], include_tests: bool = False, include_stories: bool = False) -> list[Path]:
    """Source files under root, skipping build output, vendored code, tests
    and stories (unless asked). A root that is itself a file is returned as is."""
    root = Path(root)
    exts = tuple(exts)
    if root.is_file():
        return [root] if root.name.endswith(exts) else []
    skip = set(IGNORE_DIRS)
    if not include_tests:
        skip |= TEST_DIRS
    if not include_stories:
        skip |= STORY_DIRS
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in skip and not d.startswith("."))
        for f in sorted(filenames):
            if not f.endswith(exts) or f.endswith((".min.js", ".d.ts")):
                continue
            if not include_tests and TEST_FILE.search(f):
                continue
            if not include_stories and STORY_FILE.search(f):
                continue
            out.append(Path(dirpath) / f)
    return out


def _rel(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return Path(os.path.relpath(path.resolve(), root.resolve())).as_posix()


@dataclass
class Library:
    root: Path
    components: list[Component] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)   # scanned dirs, relative to root
    files: list[str] = field(default_factory=list)     # scanned files, relative to root
    dupes: list[dict] | None = None
    location: Path | None = None                       # the library.json it came from

    @property
    def reusable(self) -> list[Component]:
        """The components another file can import (not the local ones)."""
        return [c for c in self.components if c.export != "local"]

    @property
    def local(self) -> list[Component]:
        return [c for c in self.components if c.export == "local"]

    def by_name(self) -> dict[str, list[Component]]:
        """Importable components by name (check, generate and drawings use these)."""
        out: dict[str, list[Component]] = {}
        for c in self.reusable:
            out.setdefault(c.name, []).append(c)
        return out

    def get(self, name: str) -> Component | None:
        hits = self.by_name().get(name)
        return hits[0] if hits else None

    def to_dict(self) -> dict:
        from .. import __version__
        d = {
            "format": FORMAT_VERSION,
            "generated_by": f"ophanic {__version__}",
            "root": "..",
            "sources": list(self.sources),
            "count": len(self.components),
            "components": [c.to_dict() for c in self.components],
            "files": list(self.files),
        }
        if self.dupes is not None:
            d["dupes"] = self.dupes
        return d

    def markdown(self) -> str:
        srcs = " ".join(self.sources) or "."
        reusable = self.reusable
        lines = [
            "# Component library",
            "",
            f"{len(reusable)} components in this codebase (`ophanic library {srcs}`). "
            "Reuse them by name (◆Name) and import from the path; build a new one only when none fits.",
            "",
        ]
        lines += [c.index_line() for c in reusable]
        if len(reusable) != len(self.components):
            n = len(self.components) - len(reusable)
            lines += ["", f"({n} more are defined inside a file without an export, marked local in "
                          f"library.json: the new-component check and `ophanic dupes` compare against them.)"]
        return "\n".join(lines) + "\n"


def scan(srcs: list[Path], root: Path, include_tests: bool = False, include_stories: bool = False,
         count_imports: bool = True) -> Library:
    from .react import Project
    root = Path(root).resolve()
    srcs = [Path(s) for s in srcs] or [root]
    project = Project([s.resolve() for s in srcs])
    lib = Library(root=root, sources=[_rel(s, root) or "." for s in srcs])
    seen: set[Path] = set()
    files: list[Path] = []
    for s in srcs:
        for p in walk(s, tuple(SCANNERS), include_tests, include_stories):
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                files.append(p)
    for p in files:
        try:
            if p.stat().st_size > MAX_BYTES:
                continue
        except OSError:
            continue
        ext = next((e for e in SCANNERS if p.name.endswith(e)), None)
        rel = _rel(p, root)
        lib.files.append(rel)
        lib.components += SCANNERS[ext](project, p, rel)
    lib.files.sort()
    lib.components.sort(key=lambda c: (c.name.lower(), c.name, c.path))
    if count_imports:
        importers = list(files)
        for s in srcs:  # hooks, registries and barrels in .ts files import components too
            importers += walk(s, (".ts",), include_tests, include_stories)
        counts = import_counts(lib, importers, project)
        for c in lib.components:
            c.imported_by = counts.get((c.path, c.name), 0)
        from .contracts import find_contracts
        texts = []
        for f in importers:
            src = project.sources.get(f.resolve())
            if src is not None:
                texts.append((f, src.text))
            else:
                try:
                    texts.append((f, f.read_text(encoding="utf-8", errors="replace")))
                except OSError:
                    pass
        slots = find_contracts({c.name for c in lib.components}, texts)
        for c in lib.components:
            c.contracts = sorted(slots.get(c.name, ()))
    return lib


def import_counts(lib: Library, files: list[Path], project=None) -> dict[tuple[str, str], int]:
    """How many scanned files import each component (by resolving relative
    imports to the component's file, or matching an aliased path's tail)."""
    from .react import parse_imports, resolve_module
    by_path: dict[str, list[Component]] = {}
    for c in lib.components:
        by_path.setdefault(c.path, []).append(c)
    tails = {}
    for path in by_path:
        noext = re.sub(r"\.[jt]sx?$", "", path)
        tails[noext] = path
        if noext.endswith("/index"):
            tails[noext[: -len("/index")]] = path
    counts: dict[tuple[str, str], int] = {}
    root = lib.root
    texts: list[tuple[Path, str, str]] = []
    for f in files:
        src = project.sources.get(f.resolve()) if project else None
        if src is not None:
            m, text = src.m, src.text
        else:
            try:
                text = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if "import" not in text and "export" not in text:
                continue
            m = text  # import lines need no masking, and masking every file costs
        texts.append((f, m, text))

    resolved: dict[tuple[Path, str], str | None] = {}

    def target_of(f: Path, spec: str) -> str | None:
        if spec.startswith("."):
            key = (f.parent, spec)
            if key not in resolved:
                p = resolve_module(f, spec)
                resolved[key] = _rel(p, root) if p is not None else None
            return resolved[key]
        spec_tail = spec.split("/", 1)[-1] if spec.startswith("@") else spec
        for noext, path in tails.items():
            if noext.endswith("/" + spec_tail) or noext == spec_tail:
                return path
        return None

    # barrels: `export { A, B as C } from './x'` (one level)
    barrels: dict[str, dict[str, tuple[str, str]]] = {}
    reexport = re.compile(r"^[ \t]*export\s+(?:type\s+)?\{([^}]*)\}\s*from\s+(['\"])([^'\"]+)\2", re.M)
    for f, m, text in texts:
        for mt in reexport.finditer(m):
            target = target_of(f, text[mt.start(3):mt.end(3)])
            if target not in by_path:
                continue
            for part in mt.group(1).split(","):
                bits = re.split(r"\s+as\s+", part.strip())
                if bits[0]:
                    barrels.setdefault(_rel(f, root), {})[bits[-1].strip()] = (target, bits[0].strip())
    for f, m, text in texts:
        hit: set[tuple[str, str]] = set()
        for local, (spec, imported) in parse_imports(m, text).items():
            target = target_of(f, spec)
            if target in barrels and imported in barrels[target]:
                target, imported = barrels[target][imported]
            if target not in by_path:
                continue
            for c in by_path[target]:
                if (imported == "default" and c.export == "default") or imported == c.name:
                    hit.add((c.path, c.name))
        for k in hit:
            counts[k] = counts.get(k, 0) + 1
    return counts


def _write_if_changed(path: Path, text: str) -> bool:
    try:
        if path.read_text(encoding="utf-8") == text:
            os.utime(path)  # fresh again, same bytes: git sees no change
            return False
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


def write_library(lib: Library, out_dir: Path, drawings: bool = False, dupes_md: bool = False) -> list[Path]:
    """Write library.json and library.md (and library.oph with drawings,
    library-dupes.md when asked). Returns the files that changed."""
    out_dir = Path(out_dir)
    changed = []
    if drawings:
        from .draws import drawing_for
        for c in lib.reusable:
            c.drawing = drawing_for(c)
    data = lib.to_dict()
    data["root"] = Path(os.path.relpath(lib.root, out_dir.resolve())).as_posix()
    files = {
        out_dir / LIBRARY_JSON: json.dumps(data, indent=1, ensure_ascii=False) + "\n",
        out_dir / LIBRARY_MD: lib.markdown(),
    }
    if drawings:
        files[out_dir / LIBRARY_OPH] = library_oph(lib)
    if dupes_md and lib.dupes is not None:
        from .dupes import render_markdown
        files[out_dir / DUPES_MD] = render_markdown(lib.dupes)
    for path, text in files.items():
        if _write_if_changed(path, text):
            changed.append(path)
    lib.location = out_dir / LIBRARY_JSON
    return changed


def library_oph(lib: Library) -> str:
    out = ["# Component library", ""]
    for c in lib.components:
        if not c.drawing:
            continue
        out += [f"## ◆{c.name}", f"<!-- {c.path} -->", "@default"]
        body = c.drawing.split("\n", 1)[1] if c.drawing.startswith("@") else c.drawing
        out += [body.rstrip(), ""]
    return "\n".join(out).rstrip() + "\n"


def load_library(path: Path) -> Library:
    path = Path(path)
    if path.is_dir():
        path = path / LIBRARY_JSON
    data = json.loads(path.read_text(encoding="utf-8"))
    root = (path.parent / data.get("root", "..")).resolve()
    return Library(
        root=root,
        components=[Component.from_dict(c) for c in data.get("components", [])],
        sources=list(data.get("sources", [])), files=list(data.get("files", [])),
        dupes=data.get("dupes"), location=path,
    )


def find_library(start: Path) -> Path | None:
    """The layouts/library.json for a file or directory: walk up, stopping at
    the project root (a .git), then fall back to the auto-index cache."""
    start = Path(start).resolve()
    d = start if start.is_dir() else start.parent
    for cand in [d, *d.parents]:
        if cand.name == "layouts" and (cand / LIBRARY_JSON).is_file():
            return cand / LIBRARY_JSON
        if (cand / "layouts" / LIBRARY_JSON).is_file():
            return cand / "layouts" / LIBRARY_JSON
        if (cand / ".git").exists():
            break
    try:
        from .auto import cached_library_for
        return cached_library_for(start)
    except Exception:  # noqa: BLE001  the cache is a convenience
        return None


# ---- names -------------------------------------------------------------------

@lru_cache(maxsize=4096)
def _words(name: str) -> tuple[str, ...]:
    from .react import split_name
    return tuple(w.lower() for w in split_name(name))


def words(name: str) -> list[str]:
    return list(_words(name))


class Matcher:
    """Name similarity with word weights from the library itself: a shared
    `Message` says more than a shared `Panel` when every third name is a panel."""

    def __init__(self, components: list[Component]):
        self.components = components
        df: dict[str, int] = {}
        for c in components:
            for w in set(words(c.name)):
                df[w] = df.get(w, 0) + 1
        n = max(1, len(components))
        self.weight = {w: math.log(1 + n / k) for w, k in df.items()}
        self.default_weight = math.log(1 + n)

    def w(self, word: str) -> float:
        return self.weight.get(word, self.default_weight)

    def name_score(self, a: str, b: str) -> tuple[float, list[str]]:
        la, lb = words(a), words(b)
        wa, wb = set(la), set(lb)
        shared = sorted(wa & wb)
        union = wa | wb
        # the leading word is usually the subject (Message in MessageCard), the
        # rest the kind of thing (Card), and the subject says more about reuse
        heads = {la[0] if la else "", lb[0] if lb else ""}

        def wt(x: str) -> float:
            return self.w(x) * (1.5 if x in heads else 1.0)

        jac = sum(wt(x) for x in shared) / (sum(wt(x) for x in union) or 1)
        ratio = SequenceMatcher(None, a.lower(), b.lower()).ratio()
        return 0.5 * ratio + 0.5 * jac, shared

    def suggest(self, name: str, limit: int = 3, floor: float = 0.4) -> list[tuple[Component, float, list[str]]]:
        scored = []
        for c in self.components:
            if c.name == name:
                continue
            s, shared = self.name_score(name, c.name)
            ratio = SequenceMatcher(None, name.lower(), c.name.lower()).ratio()
            if not shared and ratio < 0.75:
                continue
            if s >= floor:
                scored.append((c, s, shared))
        scored.sort(key=lambda x: (-x[1], -(x[0].imported_by or 0), x[0].name, x[0].path))
        out, seen = [], set()
        for c, s, shared in scored:
            if c.name in seen:
                continue
            seen.add(c.name)
            out.append((c, s, shared))
            if len(out) == limit:
                break
        return out


# ---- documents ---------------------------------------------------------------

def doc_component_names(doc) -> list[str]:
    """Every ◆Name a parsed document uses, in order of first appearance."""
    from ..models import NodeType
    out: list[str] = []

    def visit(node):
        if node.name and (node.type == NodeType.COMPONENT_REF or getattr(node, "component", False)):
            if node.name not in out:
                out.append(node.name)
        for ch in node.children:
            visit(ch)

    for bp in doc.breakpoints:
        visit(bp.root)
    for comp in doc.components:
        for state in comp.states.values():
            visit(state)
    return out


def mark_refs(doc, lib: Library) -> int:
    """Mark library components in the IR: node.ref = {library, path}. Returns how many."""
    from ..models import NodeType
    by_name = lib.by_name()
    count = 0

    def visit(node):
        nonlocal count
        if node.name and (node.type == NodeType.COMPONENT_REF or getattr(node, "component", False)):
            hits = by_name.get(node.name)
            if hits:
                ref = {"library": True, "path": hits[0].path, "export": hits[0].export}
                if len(hits) > 1:
                    ref["also"] = [h.path for h in hits[1:]]
                node.ref = ref
                count += 1
        for ch in node.children:
            visit(ch)

    for bp in doc.breakpoints:
        visit(bp.root)
    for comp in doc.components:
        for state in comp.states.values():
            visit(state)
    return count


@dataclass
class CheckResult:
    reused: list[str]
    declared: list[str]                      # new, with their own `## ◆Name` section here
    missing: list[tuple[str, list[tuple[Component, float, list[str]]]]]

    def lines(self, lib: Library) -> list[str]:
        out = []
        for name, sugg in self.missing:
            if sugg:
                alts = ", ".join(f"◆{c.name} ({c.path})" for c, _, _ in sugg)
                out.append(f"  ◆{name}: not in the library; you have {alts}")
            else:
                out.append(f"  ◆{name}: not in the library, and nothing close")
        for name in self.declared:
            out.append(f"  ◆{name}: new, drawn in this file (## ◆{name})")
        return out


def check_doc(doc, lib: Library) -> CheckResult:
    names = doc_component_names(doc)
    declared_here = {c.name for c in doc.components}
    have = lib.by_name()
    matcher = Matcher(lib.reusable)
    reused, declared, missing = [], [], []
    for n in names:
        if n in have:
            reused.append(n)
        elif n in declared_here:
            declared.append(n)
        else:
            missing.append((n, matcher.suggest(n)))
    for n in declared_here:
        if n not in names and n not in have and n not in declared:
            declared.append(n)
    return CheckResult(reused, declared, missing)
