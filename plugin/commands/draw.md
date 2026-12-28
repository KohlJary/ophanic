---
description: Turn an indented outline into an exact Ophanic drawing, checked against the component library
argument-hint: "[outline text | outline file] [-o layouts/view.oph]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/ophanic:*), Read, Write, Glob
---

Render an outline as an Ophanic drawing (the same code as `ophanic draw`).

The outline is `$ARGUMENTS` (text, or a path to a file). If there isn't one, ask the user what
the view should hold, or write the outline yourself from the conversation and show it first.

Outline format: indentation is containment (two spaces), `row` puts children side by side, a number
is a share of the row's width, `| text` is a line inside the box, `@desktop 90` starts a breakpoint
and sets its width in characters, and a Capitalized name becomes `◆Name`. Use the names of
components that already exist (see `layouts/library.md`, or run `/ophanic:library`).
`Name >` means Name has a drawing of its own: it's drawn collapsed (`◆Name ▸`), and with
`--split layouts/` its indented children become `layouts/Name.oph`. Past about 12 components,
split the busy regions out this way instead of drawing one wall of boxes.

Write the outline to a temporary file, then:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" draw <outline-file> -o layouts/<view>.oph
```

Choose `<view>` from the view's name. Show the drawing. If the tool lists ◆Names that aren't in the
library with suggestions, raise them: reuse an existing component, or say why this one is new.

If the command prints "Ophanic's tools need Python", or python3 is missing, tell the user that one line and stop.
