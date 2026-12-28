---
description: Find components that look built more than once, with a suggested keeper for each (a report; nothing is changed)
argument-hint: "[src-dir ...] [--limit N]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/ophanic:*), Read, Write, Glob
---

Report components that look like the same thing built more than once (the same code as `ophanic dupes`).

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" dupes $ARGUMENTS
```

Present the groups readably, strongest first: for each, the members with their paths and props, why
they look alike, and the suggested keeper (the most imported). Then give your own read of the top few
after opening the files: which really are one thing built twice, and which only look alike (siblings
that share a contract, like one renderer per plugin, are a family, not duplicates). Don't merge or
edit anything unless the user asks.

If the command prints "Ophanic's tools need Python", or python3 is missing, tell the user that one line and stop.
