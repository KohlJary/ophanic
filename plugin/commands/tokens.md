---
description: Export a drawing's design tokens as CSS variables, a Tailwind config or JSON
argument-hint: "<file.oph> [--format css|tailwind|json] [-o out]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/ophanic:*), Read, Write, Glob
---

Export the `@tokens` section of an Ophanic file (the same code as `ophanic tokens`).

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" tokens $ARGUMENTS
```

Show the result, or say where it was written.

If the command prints "Ophanic's tools need Python", or python3 is missing, tell the user that one line and stop.
