---
description: Index the UI components this project already has, so drawings and new code reuse them
argument-hint: "[src-dir ...] [--drawings]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/ophanic:*), Read, Write, Glob
---

Index this project's UI components (the same code as `ophanic library`).

Run, from the project root:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" library $ARGUMENTS
```

With no arguments it scans `src/` (or the whole project, skipping node_modules, build output, tests
and stories) and writes `layouts/library.json` and `layouts/library.md`.

Then show the user:
1. The summary line (how many components, from how many files, how long).
2. Ten or so lines from `layouts/library.md`, the components most likely to matter for what they're doing.
3. If it says some components look built more than once, offer `/ophanic:dupes` for the report.

Anything that looks wrong in the index (a junk name, missing props, a purpose that says nothing) is
worth saying plainly.

If the command prints "Ophanic's tools need Python", or python3 is missing, tell the user that one line and stop.
