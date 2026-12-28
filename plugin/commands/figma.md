---
description: Import a Figma file as an Ophanic drawing
argument-hint: "<figma-url-or-key> [--page NAME] [-o out.oph]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/ophanic:*), Read, Write, Glob
---

Import a Figma design as an Ophanic drawing (the same code as `ophanic figma`).

It needs a Figma personal access token in `FIGMA_TOKEN` (Figma > Settings > Security > Personal access
tokens). If it's not set, tell the user how to set it, and don't ask them to paste the token into the chat.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" figma $ARGUMENTS
```

Show the drawing, and offer `/ophanic:check` to match its boxes against the components the codebase has.

If the command prints "Ophanic's tools need Python", or python3 is missing, tell the user that one line and stop.
