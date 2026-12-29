---
name: draw-first
description: "Draw a UI as an Ophanic layout before building or changing it, and keep the drawings as the project's map of its interface. Use before any new view, panel, page, plugin UI or responsive change; when reviewing a layout with the user; and when asked what an interface looks like or how its parts fit. Pairs with frontend-design: Ophanic settles structure, frontend-design settles look and feel."
allowed-tools: Bash(ophanic:*), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/ophanic:*), Read, Write, Edit, Glob
---

# Draw first

Layout is spatial and code is text, so a model building UI is building blind. An Ophanic
drawing is text that *is* the layout: box-drawing characters at proportional widths. Draw it,
agree on it with the user, build from it, and keep it.

## The loop

0. **Reuse first.** Read the project's component library before drawing: `layouts/library.md`,
   or the list the prompt hook already put in front of you. (No library? `/ophanic:library` makes
   one in a second.) Draw with the names of components that already exist (`◆MessageItem`, not a
   new `◆MessageCard`), then run `ophanic check layouts/<file>.oph`: it lists every ◆Name that
   isn't in the library, with the near matches. Build a new component only when none fits, and
   say why.
1. **Find the map.** Look for the project's `layouts/` directory (one `.oph` file per view,
   panel or plugin, committed with the code). If the thing you're changing has a drawing, read
   it first. If the project has no `layouts/`, create it.
2. **Draw every state that matters**, each as its own breakpoint block in one file:
   `@desktop`, `@narrow` (phone width), and the empty, loading and error states when they
   differ (`@empty`, `@error`). Name components `◆LikeThis`; a `◆Name` that has its own file is
   a reference to it.
   **Big things: overview + zoom.** Past roughly 12 components, don't draw one wall of boxes.
   Draw an overview of the regions, give each busy region its own drawing (`Sidebar >` in the
   outline, then `ophanic draw outline.txt --split layouts/` writes `Sidebar.oph` and the rest;
   `◆Sidebar ▸` in the parent links them), and work at the level the task touches:
   `ophanic zoom layouts/<file>.oph` for the overview, `ophanic zoom layouts/<file>.oph Sidebar`
   to drop into one region.
3. **Check it parses:** `ophanic parse layouts/<file>.oph > /dev/null`. A drawing that doesn't
   parse has a broken box; fix it before showing it.
4. **Agree on it.** Show the user the drawing (not a description of it) and change the drawing
   until it's right. This is the cheap place to change your mind.
5. **Build from it.** Widths are proportions: a box a quarter of the line is about a quarter of
   the width. Then, for look and feel, use the `frontend-design` skill if it's installed.
6. **Look at what you built.** Run `ophanic see <page or url> --against layouts/<file>.oph`
   (`/ophanic:see`). It renders the page at desktop and phone width and prints a tile map (a
   glyph per `data-c` component, so tag what you build with `data-c="Name"`) and the differences
   from the drawing in plain words: missing, extra, shown where the drawing hides it, wrong
   order, wrong containment, widths off. Fix the differences once, in the code or the drawing,
   whichever is wrong, and run it again.
7. **Keep it true.** When the built UI differs from the drawing (it will), update the drawing
   in the same commit. A stale drawing is worse than none.

## Running the tools

Every `ophanic <cmd>` here runs as `python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" <cmd>`: the
plugin's own front door, which uses `ophanic` from PATH when it's new enough and the plugin's
bundled copy otherwise, so nothing needs installing. Most have a slash command too:
`/ophanic:library`, `/ophanic:check`, `/ophanic:draw`, `/ophanic:see`, `/ophanic:zoom`,
`/ophanic:dupes`, `/ophanic:generate`.

## Don't hand-draw the boxes: `ophanic draw`

Counting characters to keep walls aligned is the expensive part, and models are bad at it.
Write the tree instead and let the tool draw it, exact, already parse-checked:

```
# ChatView
@desktop 90
ChatView row
  Servers 1
  MessageList 4 | newest at the bottom
  RightBar 1
@narrow 40
ChatView
  MessageList
  Composer
```

`ophanic draw outline.txt -o layouts/chat.oph` (or pipe it on stdin). Indentation is
containment (two spaces), `row` puts children side by side, a number is a share of the row's
width, `| text` is a line inside the box, `@name 90` is a breakpoint and its width in
characters, a Capitalized name becomes `◆Name`. Edit the outline and re-draw; don't patch the
boxes. Hand-draw only when you need a shape the outline can't say.

## Syntax

```
# ChatView

@desktop
┌────────────────────────────────────────────────────────────────┐
│┌──────────┐ ┌──────────────────────────────────┐ ┌────────────┐│
││◆Servers  │ │◆MessageList                      │ │◆RightBar   ││
│└──────────┘ └──────────────────────────────────┘ └────────────┘│
└────────────────────────────────────────────────────────────────┘

@narrow
┌──────────────────────┐
│┌────────────────────┐│
││◆MessageList        ││
│└────────────────────┘│
│┌────────────────────┐│
││◆Composer           ││
│└────────────────────┘│
└──────────────────────┘
```

- Each box is its own `┌─┐ │ └─┘`; nesting is containment, boxes side by side are a row, boxes stacked are a column.
- **Shared walls parse** (`├ ┬ ┴ ┤ ┼` grids, as SPEC.md draws them): every cell is its own box, and a header over a sidebar | content split comes out as a column holding a row. Both styles are fine, and they mix: separate boxes beside a grid or inside its cells. The one thing that won't flatten into rows and columns is a pinwheel (cells that interlock with no wall running clean across), so give that one separate boxes.
- `◆Name` labels a component. Plain text in a box is placeholder content.
- `@name` starts a breakpoint or state. `# Title` heads the file.
- Full spec: `SPEC.md` in the Ophanic repository.

## The CLI

- `ophanic library [src]`: index the components the codebase already has (`layouts/library.md`).
  The plugin also does this on its own, into a cache, whenever a prompt is about UI.
- `ophanic check <file.oph>`: every ◆Name that isn't in the library, with near matches.
- `ophanic dupes`: components that look built more than once, with a suggested keeper.
- `ophanic edit FILE.outline 'move ◆People left of ◆Inbox; size ◆People 2'`: when the user wants a
  drawing changed, send commands instead of writing the outline again, and don't build the page until
  they say yes. Also `add`, `remove`, `swap`, `rename`, `text`, `undo`; `ophanic edit --help` has them all.
- `ophanic tell FILE.outline`: once the layout is settled, build from this instead of the drawing. It's
  the same layout as written instructions, and it never wraps a row the way a narrow drawing can.
- `ophanic draw [outline]`: an indented outline in, exact boxes out, already parse-checked.
  `Name >` collapses a box that has its own drawing; `--split DIR` writes those drawings too.
- `ophanic zoom <file.oph> [Name] [--depth N]`: the overview (nested regions collapsed), or one
  region's own drawing.
- `ophanic parse <file.oph> [--pretty]`: the drawing as JSON (the check in step 3).
- `ophanic see <page.html | url> [--against <file.oph>]`: the built page as a tile map at 1280 and
  390px, a legend and notices; with `--against`, the differences from the drawing. Needs Chromium
  or Chrome on the machine (or `pip install 'ophanic[see]'`); it says so in one line if there's none.
- `ophanic generate <file.oph>`: a React skeleton from a drawing; library components are
  imported from their files, not scaffolded. A starting point, not the final code.
- `ophanic tokens <file.oph>`: design tokens to CSS or a Tailwind config.
- `ophanic figma`: import a Figma file as a drawing.
- `ophanic reverse <component.tsx>`: a drawing *from* existing code. **It isn't reliable on
  real components yet.** It reads TSX with patterns, not a parser, so on anything with hooks or
  handlers it labels boxes with code fragments. Use it only for a rough nesting sketch of simple
  components; for anything else, read the component and draw it by hand.

## Not for

A single element, or a non-visual change (copy, a colour, a bug in a handler). Structure that
isn't a UI (plans, data flow, a codebase's parts, who relates to whom) is the `lay-it-out` skill.
