---
description: Ask the atlas what a change touches (impact, relations, who-calls, who-hits, what-does, path) or for refactor reports (orphans, dupes-flow, hotspots, layer-leaks)
argument-hint: "impact NAME | impact TABLE.COLUMN | relations [TABLE] | who-calls NAME | who-hits 'METHOD /path' | what-does ELEMENT | path A B | orphans [--confidence high] | dupes-flow | hotspots | layer-leaks"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/ophanic:*), Read, Glob
---

Query the project's atlas (build it first with /ophanic:atlas if this says there isn't one). Every
answer is an Ophanic drawing of just that part of the graph, with file:line on each box; add
`--json` for the raw subgraph.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" query $ARGUMENTS
```

- `impact X`: upstream back to the UI elements and pages that reach X, downstream to the stores and
  broadcasts it touches (and who listens). Run it before renaming, removing or changing shared code.
- `impact TABLE` or `impact TABLE.COLUMN`: what deleting a row does. Which rows die with it, which keys
  go null, which make the delete fail, which links are left dangling because no key was declared, and
  the code, endpoints and pages on every table it hits. Run it before changing a schema or a delete.
- `relations TABLE`: one table and its neighbours by key; `relations` alone lists the columns that act
  like keys but aren't declared, each with its evidence. Some are deliberate: read the code first.
  Reads Drizzle tables and SQL inside JS/TS strings; other ORMs and .sql files, not yet.
- `who-calls X`, `who-hits 'POST /x'`, `what-does ELEMENT`, `path A B` (shortest signal path).
- `orphans`: code nothing reaches, grouped by area, each with confidence and its last git touch.
  High means nothing references it; low means only a registry, a dynamic path or an outside caller
  could. Open the file and check before deleting anything.
- `dupes-flow`, `hotspots`, `layer-leaks`: refactor reports with evidence, a one-line suggestion and
  the blast radius each. They're reports: change nothing unless the user asks.

Show the drawing in a code block, then your own read: which findings hold up once you open the code.

If the command prints "Ophanic's tools need Python", or python3 is missing, tell the user that one line and stop.
