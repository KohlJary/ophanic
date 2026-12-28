---
description: See what was actually built, as a tile map, and how it differs from its drawing
argument-hint: "<url | file.html> [--against layouts/view.oph] [--widths 1280,390] [--state NAME=JS]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/ophanic:*), Read, Glob
---

Render the page and look at it (the same code as `ophanic see`).

The target is `$ARGUMENTS`: a URL (a running dev server) or an `.html` file. If there's no target,
use the page you've been building in this conversation. If the project has a drawing for it in
`layouts/`, compare against it:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" see <target> --against layouts/<view>.oph
```

What comes back, per width (1280 and 390 by default) and per state:
- **A tile map.** One glyph per component (from `data-c="Name"` attributes, else `--select`, else the
  page's landmarks), each cell showing the smallest component over it, `.` for empty floor and `?`
  for visible text that no component covers. Columns are the viewport's width; the header says how
  many pixels a cell is.
- **A legend**: glyph, name (indented by nesting), width and height as % of the viewport, position.
  Hidden components are listed as hidden.
- **Notices**: sideways scroll, text overflowing its box, siblings overlapping, an empty state
  showing next to real items.
- With `--against`: **the differences**, one per line: missing, extra, shown where the drawing hides
  it, wrong containment, wrong order, widths off by more than 10%.

States: `--state open="document.querySelector('#menu').click()"` runs the snippet before capture and
adds a map per width. A drawing block named after a state (`@open`) is compared with that state.

Show the user the map and the differences. Then fix each difference once, in the code or in the
drawing (whichever is wrong; say which), and run it again to confirm. Don't loop more than twice:
what's left after that is worth a sentence to the user, not more edits.

If it prints "ophanic see needs a headless browser", tell the user that line and stop. If it prints
"Ophanic's tools need Python", or python3 is missing, tell the user that one line and stop.
