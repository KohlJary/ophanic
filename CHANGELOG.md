# Changelog

## Unreleased

- **`ophanic edit`.** Change an outline by saying what moves (`move People left of Inbox; size People 2`)
  and get the new drawing; `undo` takes it back. Boxes you didn't name keep their order and their place in the tree.
  `size` on a box stacked in an unnamed column widens that column.
- **`ophanic tell`.** Turns a settled outline into written build instructions. Pages built from them followed
  the layout 99.7% of the time against 92.7% from the drawing, for 20% less (Haiku 5.5, bet #342).
- When a drawing runs out of room and wraps a row, the note now says a builder will copy the wrap.
- `edit` takes "Cards row" for `Cards`.
- **Tables.** The atlas reads tables, columns and foreign keys (Drizzle, and SQL in JS/TS strings) and
  joins them to the code on each table. `query impact TABLE` follows a delete through the cascades;
  `query relations` draws a table's neighbours and lists links nobody declared. On Babelr: 98 of 98
  keys and delete rules match its migrated database.
- `query impact` on a table or other store used to find nothing upstream; it now reaches the code,
  endpoints and pages that touch it. Joined tables count as touched.

## ophanic 1.3.0 · plugin 1.6.0 (2026-12-28)

Merged: `library-rank` (the prompt's index ranked by the prompt), `see` (the built page as a tile
map), `nesting` (◆Name refs, @detail views, `zoom`) and `atlas` (a full-stack app as linked maps,
`query`, orphans, atlas hooks).

The hooks, after bet #316's 10-ticket build on Babelr's client, where 1.5.0 didn't cut duplication:

- **Gate.** The library goes in on any prompt that asks to build, add, change or fix something; the
  UI keyword list is gone (it matched 0 of 10 real tickets without a label line). Non-code prompts
  (questions, git chores, "don't change anything", chatter) stay out. On 111 unlabeled prompts
  (`ophanic/tests/fixtures/gate_prompts.json`): 69 of 69 asks hit, 2 of 42 non-code prompts let in.
- **Heads-up.** Only duplicate groups the prompt is about (a member's subject word in the prompt, and
  in its top 20), most related first; nothing when none is.
- **Local components.** Capitalized functions returning JSX are indexed even when not exported
  (`export: "local"`). The catch and `ophanic dupes` compare against them; the prompt's index,
  `check` and `generate` leave them out.
- **Catch.** Its own score (containment, input props at half) and bar 0.35, set on fresh pairs, not
  #316's: 20 of 22 copies caught, no wrong flags. A parent that forwards a child's props yields to
  the child.
- **Draw-first.** The session line and the prompt nudge send the model to draw-first only for a new
  view, page or panel, or a layout change.
- **Budget.** The library and the atlas share one prompt injection of about 4k characters.
- **`see` says why a browser won't start.** An installed Chromium that dies on launch no longer reads as
  "install Chromium"; a blocked sandbox (CI, containers, Ubuntu 23.10+) names the fix, `OPHANIC_NO_SANDBOX=1`.
- The plugin's resolver now needs ophanic 1.3.0 on PATH, so an older install doesn't shadow the
  bundled copy.
