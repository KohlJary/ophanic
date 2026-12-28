---
description: See a big drawing at the right level - the overview with nested regions collapsed, or one region's own drawing
argument-hint: "[file.oph] [Name] [--depth N]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/ophanic:*), Read, Glob
---

Zoom a drawing (the same code as `ophanic zoom`). Dwarf Fortress z-levels: the overview, then the
floor you're working on.

The arguments are `$ARGUMENTS`: a file, optionally a component name and `--depth N`. With no file,
use the `.oph` file you've been working on in this conversation, else the one in `layouts/` the
task is about.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" zoom <file.oph>                # overview
python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" zoom <file.oph> <Name>         # one region
python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" zoom <file.oph> --depth 2      # open two levels
```

The overview collapses every nested region to one box; `◆Name ▸` means it has a drawing of its own
(a `## ◆Name` section, `Name.oph` next to the file or in `layouts/`, or the library's). A name shows
its `@detail` views first, else its own drawing as written, else the region as drawn in the file.

Show the result. When the task touches one region, say which and work in that region's drawing,
not the whole file. If it says a `▸` has no drawing, offer to draw it.

If the command prints "Ophanic's tools need Python", or python3 is missing, tell the user that one line and stop.
