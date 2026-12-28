"""ophanic see: what got built, as a tile map a text model can read.

A drawing gives a model intent. `see` gives it eyes: the page rendered in headless
Chromium, each component's box projected onto a character grid (Dwarf Fortress style:
one glyph per component, '.' for floor), a legend, a few notices, and, with a drawing,
the differences between what was drawn and what was built.

The projection, legend, notices and diff are pure Python (grid.py, drawing.py, diff.py).
Only browser.py needs a browser, and it imports nothing outside the standard library
unless Playwright is installed.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .browser import BrowserMissing, NEED_BROWSER, available, capture_all, parse_state
from .diff import BlockDiff, diff_all, render_diff, widths_for
from .drawing import load_drawing
from .grid import Capture, capture_from_raw, capture_json, project, render_text

__all__ = ["see", "SeeResult", "BrowserMissing", "NEED_BROWSER", "available", "parse_state"]


@dataclass
class SeeResult:
    target: str
    backend: str
    captures: list[Capture]
    cols: int
    max_rows: int
    drawing: str | None = None
    diffs: list[BlockDiff] = field(default_factory=list)

    def text(self) -> str:
        parts = []
        for cap in self.captures:
            parts.append(render_text(cap, project(cap, self.cols, self.max_rows), title=self.target))
        if self.drawing is not None:
            parts.append(render_diff(self.diffs, self.drawing))
        return "\n\n".join(parts)

    def to_dict(self) -> dict:
        out = dict(target=self.target, backend=self.backend,
                   captures=[capture_json(c, project(c, self.cols, self.max_rows)) for c in self.captures])
        if self.drawing is not None:
            out["against"] = self.drawing
            out["diff"] = [dict(block=d.block, state=d.state, width=d.width, skipped=d.skipped or None,
                                differences=d.items) for d in self.diffs]
        return out


def see(target: str, widths: list[int] | None = None, states: list[tuple[str, str]] | None = None,
        select: str | None = None, cols: int = 64, max_rows: int = 40, depth: int = 3,
        against: str | None = None, tolerance: float = 0.10, backend: str = "auto") -> SeeResult:
    widths = sorted(set(widths or [1280, 390]), reverse=True)
    states = list(states or [])
    layouts = load_drawing(against) if against else []
    if layouts:
        widths = sorted(widths_for(layouts, widths), reverse=True)
    used, raws = capture_all(target, widths, states, select=select, depth=depth, backend=backend)
    caps = [capture_from_raw(raw, state, w) for state, w, raw in raws]
    res = SeeResult(target=target, backend=used, captures=caps, cols=cols, max_rows=max_rows)
    if against:
        res.drawing = against
        res.diffs = diff_all(layouts, {(c.state, c.width): c for c in caps},
                             [s for s, _ in states], widths, tolerance)
    return res
