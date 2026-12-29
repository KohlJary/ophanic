---
description: Write a settled layout out as build instructions, then build from those
argument-hint: "<outline file>"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/ophanic:*), Read, Glob
---

Turn an outline the user has agreed to into written build instructions (the same code as `ophanic tell`).

The outline is `$ARGUMENTS`. If there isn't one, use the outline from this conversation. If the layout
isn't settled yet, show the drawing and change it with `/ophanic:edit` first.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" tell <outline-file>
```

Build from what it prints, and keep the drawing for the user. If the two seem to disagree, the
instructions are right: a drawing can run out of room and wrap a row that should be one line.

If the command prints "Ophanic's tools need Python", or python3 is missing, tell the user that one line and stop.
