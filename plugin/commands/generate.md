---
description: Generate a React skeleton from a drawing, importing components the codebase already has
argument-hint: "<file.oph> [-o out.jsx] [--tailwind | --no-tailwind]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/ophanic:*), Read, Write, Glob
---

Generate React from an Ophanic drawing (the same code as `ophanic generate`).

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" generate $ARGUMENTS
```

◆Names that are in the component library are imported from their files, not scaffolded. Names that
aren't in the library are flagged in comments at the top. Show the code, point out which components
were reused, and treat the rest as a starting point, not the final code.

If the command prints "Ophanic's tools need Python", or python3 is missing, tell the user that one line and stop.
