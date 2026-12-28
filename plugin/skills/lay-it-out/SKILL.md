---
name: lay-it-out
description: "Any time you have to keep track of how things relate hierarchically or spatially, use this. Organize anything that has structure as a spatial text drawing, not prose or a flat list: plans and epics, a codebase's parts, a system's state, who relates to whom, a schedule, a triage. Use when you're holding more than a handful of related things and their arrangement matters (containment, adjacency, size, order), when a list has gone flat and stopped meaning anything, or when the user asks to map, sort, organize or see the shape of something. For UI layouts use draw-first instead."
allowed-tools: Bash(ophanic:*), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/ophanic:*), Read, Write, Edit, Glob
---
> Run `ophanic <cmd>` as `python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" <cmd>` (the plugin's front door: `ophanic` from PATH when new enough, else its bundled copy, no install needed).


# Lay it out

The rule (Kohl, 2026-12-28): any time you gotta keep track of how shit relates hierarchically
or spatially, that's Ophanic.

Text is all you need, if the text is arranged. A flat list makes every item look the same size
and the same distance from every other. A drawing says what's inside what, what sits next to
what, what's big and what's a footnote, and a model reads that straight off the characters
instead of rebuilding it from sentences. (The theory, and how much of it is tested: `doc/`
in the Ophanic repository, `ophanic-implications.md` first.)


**Don't count characters.** Write the structure as an indented outline and run
`ophanic draw` on it (stdin or a file): indentation is containment, `row` puts children side
by side, a number is a share of width, `| text` is a line inside a box. You get exact boxes
that already parse. Edit the outline, not the boxes.

## When

- You're juggling more than about seven related things and the relationships matter.
- A list has gone flat: 58 plans in one column, every one of them "draft."
- The user asks what something looks like, how its parts fit, or where a thing belongs.
- Before a big sort, merge or cleanup: draw where everything is, then where it should go.

## How

1. **Pick what space means.** Decide before drawing, and say it in one line at the top:
   containment = belongs to, left-to-right = order or flow, width = size or weight,
   stacked = alternatives or siblings. One meaning per axis, kept for the whole drawing.
2. **Draw it** in Ophanic syntax (or write the outline and let `ophanic draw` do it): separate
   boxes or shared-wall grids, both parse. `◆Name` for a thing with an identity, plain text for detail. Width is a claim:
   a box twice as wide says twice as big, so draw it that way or keep widths equal on purpose.
   **Big things: overview + zoom.** Past roughly 12 things, draw an overview of the regions
   (projects, subsystems), give each busy region its own drawing (`Babelr >` in the outline;
   `ophanic draw outline.txt --split DIR` writes `Babelr.oph` from its children), and work at the
   level the task touches: `ophanic zoom <file>` for the overview, `ophanic zoom <file> Babelr`
   to drop into one.
3. **Check it parses:** `ophanic parse <file> > /dev/null`. A broken box is a broken claim.
4. **Read it back before you act on it.** The drawing is where you notice the orphan sitting
   outside every box, the column that's all one person's, the box that's empty. Say what the
   shape shows. That's the point of drawing it.
5. **A drawing is a view, not a store.** It shows the present along the axes you drew, and
   drops everything else: the second "belongs to" that containment couldn't hold, and all
   history. When you're tracking state over time (a triage, a long session, notes you'll
   read cold later), keep the facts flat, one line per thing with every field
   (`id · project · parent · owner · status`) plus a log of changes, and redraw the map from
   them when you need to see the shape. Don't hand-edit a big drawing as your only memory.
   (Measured: a fresh model answering from its own hand-kept drawing scored 82% against 99%
   from flat notes on the same 40-turn triage. With the conversation in context they tied.)
6. **Keep it if it's a map.** A drawing that stays true (a project map, a memory layout) goes
   in the repo next to what it describes, and changes when that changes. A one-off sort can live
   in the conversation.

## Shapes that work

- **Belongs-to:** projects as outer boxes, epics inside, plans inside those. Anything with no
  box around it is an orphan, visibly.
- **Flow:** stages left to right, each a box, the thing moving through them named in each.
- **Before/after:** two drawings of the same things, same widths, so the move is the difference.
- **Weight:** box widths proportional to size (items, lines, time, money) when size is the story.

```
@belongs-to  (containment = belongs to; width = rough item count)
┌──────────────────────────────────────┐ ┌───────────────────┐ ┌────────────┐
│ ◆babelr                              │ │ ◆daemon-core      │ │ (no goal)  │
│ ┌──────────────────┐ ┌─────────────┐ │ │ ┌───────────────┐ │ │ Lunar      │
│ │ ◆Daemon-first    │ │ ◆Show work  │ │ │ │ ◆Stranger run │ │ │ librarian  │
│ │ 40/59            │ │ 11/14       │ │ │ │ 14/25         │ │ │ 0/19       │
│ └──────────────────┘ └─────────────┘ │ │ └───────────────┘ │ │            │
└──────────────────────────────────────┘ └───────────────────┘ └────────────┘
```

## A codebase's signal web: the atlas

For a full-stack app, don't draw its structure by hand: `python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" atlas`
maps it (sitemap → page views → endpoints → call trees → stores, linked by `◆Name ▸`), and
`ophanic query impact X` / `ophanic atlas trace X` draw just the part you're about to touch. Ask it
before changing shared code, and `ophanic query orphans` before a cleanup.

## Not for

A single fact, a short list where order is all there is (number it), or prose that argues
(the argument is the structure). And never in place of the real data: the drawing points at
the source, it doesn't replace it.
