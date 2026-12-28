---
description: Check a drawing's ◆Names against the component library and suggest existing components for new ones
argument-hint: "[file.oph] [--strict]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/ophanic:*), Read, Write, Glob
---

Check which components in a drawing already exist in this codebase (the same code as `ophanic check`).

The file is `$ARGUMENTS` if given; otherwise the `.oph` file you've been working on in this
conversation, else the most recently changed file in `layouts/`.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" check <file.oph>
```

If it says there's no library yet, run `python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" library` first, then check again.

Show the result. For each ◆Name that isn't in the library, look at the suggestions: if one fits,
offer to rename the box in the drawing to it; if none fits, say why a new component is warranted.

If the command prints "Ophanic's tools need Python", or python3 is missing, tell the user that one line and stop.
