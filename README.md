# Ophanic

*Named for the Ophanim — the "wheels within wheels" covered in eyes. Nested structures that see.*

**Your model can write anything and see nothing. Ophanic is the eyes.**

It ships a page it never looked at, next to a component it didn't know you had, wired to an endpoint it guessed about. Ophanic turns all three into text it can read: the page it built, the parts you already own, and what's connected to what.

**It sees what it built.** `ophanic see` renders the page and hands back a map in plain text. This one is real: a support console a model built, which our own layout checklist scored 100 out of 100.

```
$ ophanic see console.html
    0         1         2         3         4         5         6
  0 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
  1 BBBBBBBBBBBBBDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDHHHHHHHHHHHHHH
  3 CCCCCCCCCCCCCDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDHHHHHHHHHHHHHH
    ⋮
 18 CCCCCCCCCCCCCEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEHHHHHHHHHHHHHH
 19 ?????????????EFFFEEEEEEEEEEEEEEEEEEEEEEEEEEEEGGGEHHHHHHHHHHHHHH
  A AppTopBar   B QueueFilters   C QueueList   D ConversationThread
  E ReplyBox    F MacrosButton   G SendButton  H CustomerDetails
notices
  - text outside every component ('?' on the map): "No conversations" (y749)
  - empty-state text "No conversations" is showing next to 3 real items
```

<sub>Rows and the legend trimmed to fit.</sub>

"No conversations," it says, under three conversations. The checklist never noticed. Give `see` a drawing with `--against` and it also lists where the build and the plan disagree.

**It knows what you've already built, and it reuses it.** Every codebase has three message cards because nobody remembered the first two. Ophanic indexes the UI components a project already has (name, file, props, a one-line purpose, how many places import it), puts the part of that list that fits in front of the model whenever you ask it to build or change something (the generic building blocks always, then whatever the ask is about), and the model draws with `◆MessageItem` instead of inventing `◆MessageCard`. When it writes a new component anyway, the plugin catches it on the spot: "◆ChatBubble (src/components/ChatBubble.tsx) looks like the same thing. Reuse it unless there's a reason," with the import and the props to pass. And it finds the ones already built twice: `ophanic dupes` groups the lookalikes and names the keeper (the most imported). Nobody has to know any of this exists: the plugin builds the index on its own, outside your repo, the first time you ask for something. On Babelr: 159 components from 132 files, indexed in under a second.

Over a ten-ticket build in that codebase, Haiku 5.5 with the hooks on left about a third fewer duplicate components than without them (3.8 against 5.7 per run), at 58% of the cost. That's three runs a side in one codebase, and an earlier version of the plugin made duplication worse before we fixed it.

**It sees what's wired to what.** `ophanic atlas` maps a full-stack app from its code: pages, components, endpoints, functions, stores. `ophanic atlas trace` follows one signal end to end, and `ophanic query impact X` says what a change to X reaches. Babelr's 441 files and 347 endpoints take about five seconds, with no model involved.

**And it draws, for the two of you.** Write an indented outline and Ophanic makes the boxes, exact to the character:

```
$ ophanic draw outline.txt
```

```
@desktop 60                 @desktop
App row                     ┌──────────────────────────────────────────────────────────┐
  Sidebar 1 | channels      │ ◆App                                                     │
  Chat 3                    │ ┌────────────┐ ┌───────────────────────────────────────┐ │
    MessageList             │ │ ◆Sidebar   │ │ ◆Chat                                 │ │
    Composer                │ │ channels   │ │ ┌───────────────────────────────────┐ │ │
                            │ │            │ │ │ ◆MessageList                      │ │ │
                            │ │            │ │ └───────────────────────────────────┘ │ │
                            │ │            │ │ ┌───────────────────────────────────┐ │ │
                            │ │            │ │ │ ◆Composer                         │ │ │
                            │ │            │ │ └───────────────────────────────────┘ │ │
                            │ └────────────┘ └───────────────────────────────────────┘ │
                            └──────────────────────────────────────────────────────────┘
```

A human sees "the sidebar's on the wrong side" at a glance, before a line of code exists. Nobody reads a 400-word layout plan. And changing your mind is one line, not a new drawing: `ophanic edit chat.outline 'move ◆People left of ◆Inbox'`. Settle it there, then build once. In our test that cost 44% less than building the page and changing it eight times, and it was ahead by the second change.

When it's settled, `ophanic tell chat.outline` writes it out as instructions for the model that builds it. You get the picture, it gets the words. Pages built from the words matched the layout 99.7% of the time, against 92.7% from the drawing.

## What we got wrong

Ophanic started as "models think better when they draw the layout first." We spent a day trying to prove that, with twenty-one bets written down before we ran them, and it didn't hold up. The full list is in **[We Tried to Kill It Twenty-One Times](doc/what-we-tried.md)**. The short version:

| We thought | What happened | What we changed |
|---|---|---|
| Drawing first makes a model build better pages. | Haiku 5.5 was already near perfect without it. It did help the older Haiku on odd layouts (81 to 93), but a written plan helped too. Haiku 5.5 might be drawing in its head already. We can't see its thinking, so who knows?! | The pitch. Ophanic is for looking at what got built. |
| A drawing makes a good memory. | It lost to plain notes, 82 to 99, when it was the model's only memory. An index drawn as a map sent people to the right place 68% of the time, a table of contents 79%. | Keep memory as a plain list. A drawing is a view of it. |
| Our plugin would cut duplicate components. | The first version left more of them than no plugin at all. | We rebuilt when it wakes up and what it shows. The next version left about a third fewer. |

The biggest win wasn't about drawing first. A model that rewrote its notes every night slid from 96% right to 75% over forty nights. The same model, only saying what changed while code did the filing, ended at 96%. `ophanic edit` works the same way.

Two front doors, one implementation. Install either or both:

```
claude plugin marketplace add KohlJary/ophanic
claude plugin install ophanic@ophanic   # the plugin: hooks, skills and /ophanic:* commands; needs only python3
pipx install ophanic                    # the CLI: the same commands in your shell, scripts and CI
```

The plugin carries its own copy of the tools, so it works with no pip install, and it uses the CLI instead when one at least as new is on your PATH. Every CLI command has a slash command: `ophanic library` is `/ophanic:library`, `ophanic check` is `/ophanic:check`, and so on.

Also in 1.1: **design tokens** (`pad:$space-3 tone:$surface` in a box, values defined once in `@tokens`, output as CSS variables or Tailwind) and **shared-wall grids** (`├┬┼` layouts parse cell by cell).

---

> *"I see nobody on the road," said Alice.*
> *"I only wish I had such eyes," the King remarked in a fretful tone. "To be able to see Nobody! And at that distance, too!"*
>
> — Lewis Carroll, *Through the Looking-Glass*

**[Read the theory →](doc/)** Why spatial text encoding might matter beyond layout.

## The Problem

Models got good at layout. They can hold a page in their head from a plain description and write the CSS for it. What they still can't do is **look**: at the page that actually rendered, at the component three folders over, at what breaks when they rename a field.

## The Solution

Give it to them as text, because text is what they read. A drawing, a rendered page and a codebase all fit on the same grid:

```
┌─────────────────────────────────────────────┐
│ ◆Navbar                                     │
├────────────┬────────────────────────────────┤
│ ◆Sidebar   │ ◆ContentArea                   │
└────────────┴────────────────────────────────┘
```

Fixed-width Unicode box-drawing characters encode proportional spatial relationships in plain text, readable by a person and a model alike.

## Status

**Core toolchain complete.** Parser, React adapter, reverse adapter, and Figma import are functional.

- [x] Parser — read box-drawing characters, emit layout IR
- [x] React adapter — generate components from IR
- [x] Reverse adapter — generate diagrams from existing React/CSS
- [x] Figma import — generate diagrams from design files (no automated tests yet)
- [x] `see` — a rendered page as a text map, with notices, and a diff against its drawing
- [x] Component library — index, reuse hints, duplicate reports
- [x] Atlas — a full-stack app as linked maps, with `trace` and `query`
- [x] Design tokens, phase 1 — `pad:$space-3 tone:$surface` in a box, values once in `@tokens`, CSS vars or Tailwind out ([spec](doc/ophanic-tokens-SPEC.md))

## Installation

### CLI Tool

```bash
# With pipx (recommended)
pipx install git+https://github.com/KohlJary/ophanic.git

# Or with pip
pip install git+https://github.com/KohlJary/ophanic.git

# For development
git clone https://github.com/KohlJary/ophanic.git
cd ophanic
pipx install -e .
```

### Claude Code Plugin

```bash
# Clone the repo
git clone https://github.com/KohlJary/ophanic.git

# Symlink the plugin to Claude Code's plugin directory
mkdir -p ~/.claude/plugins/cache/local
ln -s /path/to/ophanic/plugin ~/.claude/plugins/cache/local/ophanic

# Register the plugin (add to installed_plugins.json)
# Or just use the /diagram command after symlinking
```

## CLI Usage

### Parse `.oph` files to IR

```bash
# Parse and output JSON IR
ophanic parse layout.oph --pretty

# Parse specific breakpoint
ophanic parse layout.oph --breakpoint mobile
```

### Generate React from `.oph`

```bash
# Generate React/Tailwind components
ophanic generate layout.oph --target react

# Without Tailwind classes
ophanic generate layout.oph --target react --no-tailwind

# Output to file
ophanic generate layout.oph --target react -o components.jsx
```

### Reverse-engineer React to `.oph`

```bash
# Generate diagram from React component
ophanic reverse src/components/Dashboard.tsx

# With explicit CSS file
ophanic reverse src/components/Dashboard.tsx --css src/components/Dashboard.css

# Custom diagram width
ophanic reverse src/components/Dashboard.tsx --width 100

# Output to file
ophanic reverse src/components/Dashboard.tsx -o dashboard.oph
```

### Import from Figma

```bash
# Set your Figma token (get from Figma > Settings > Security > Personal access tokens)
export FIGMA_TOKEN=your_token_here

# Import from Figma URL
ophanic figma "https://www.figma.com/file/abc123XYZ/MyDesign"

# Or use the file key directly
ophanic figma abc123XYZ

# Custom diagram width
ophanic figma abc123XYZ --width 100

# Filter to specific pages
ophanic figma abc123XYZ --page "Desktop" --page "Mobile"

# Limit traversal depth (faster for large files)
ophanic figma abc123XYZ --depth 3

# Output to file
ophanic figma abc123XYZ -o design.oph
```

### Look at what got built: `see`

```bash
ophanic see page.html                              # maps at 1280 and 390 px, plus notices
ophanic see http://localhost:5173 --widths 1280,768,390
ophanic see page.html --against layouts/page.oph   # where the build and the drawing disagree
ophanic see page.html --state open="document.querySelector('#menu').click()"
```

It needs Chromium or Chrome. In CI, containers and other places that block the browser's sandbox,
set `OPHANIC_NO_SANDBOX=1` for pages you trust.

### Follow the wires: `atlas`, `query`

```bash
ophanic atlas                          # map the app into layouts/atlas/
ophanic atlas trace "send a message"   # one signal, end to end
ophanic query impact getMembers        # what a change reaches
ophanic query impact threads.id        # what deleting a row does: dies, goes null, blocks, dangles
ophanic query relations                # links between tables nobody declared
ophanic query orphans                  # code nothing seems to use (check before deleting)
```

### Reuse what's there: `library`, `check`, `dupes`

```bash
# Index the components this project has: layouts/library.json (for tools)
# and layouts/library.md (one line each, for people and models)
ophanic library src/
ophanic library src/ --drawings     # plus a tiny box per simple component (layouts/library.oph)

# Which ◆Names in a drawing aren't components yet, and what you have that's close
ophanic check layouts/chat.oph      # --strict exits 1 if any aren't in the library (for CI)

# Components that look built more than once, with a suggested keeper (a report; changes nothing)
ophanic dupes src/                  # --json for tools

# Keep the index in git (layouts/) instead of a cache, so reviews see new components and dupes
ophanic library --keep-in-repo      # writes library = "repo" to .ophanic.toml
```

With a library, `ophanic parse` marks each `◆Name` it has (`"ref": {"library": true, "path": ...}`),
`ophanic draw` says which names were reused and which are new, and `ophanic generate` imports existing
components from their files instead of scaffolding new ones.

Indexing reads React (`.tsx`, `.jsx`, `.js`) with a small lexer, not an LLM, and skips
`node_modules`, build output, tests and stories (`--include-tests`, `--include-stories` to keep them).
The scanner is chosen by file extension (`ophanic/library/core.py`, `SCANNERS`), so Vue and Svelte
can plug in later.

### Big things: an overview, and zoom

One drawing of a whole app is a wall of boxes nobody reads. So a drawing can refer to others: a
`◆Name` with a drawing of its own *is* a reference to it (SPEC.md, Component References), and
`ophanic zoom` moves between the levels, like z-levels in Dwarf Fortress: see the map, then drop to
the floor you're working on.

```bash
ophanic zoom layouts/chat-view.oph               # the overview: nested regions collapsed to one box each
ophanic zoom layouts/chat-view.oph DaemonRoom    # that region: its own drawing, as written
ophanic zoom layouts/chat-view.oph --depth 2     # open two levels, following refs into their files
ophanic parse layouts/page.oph --expand          # the IR with every ref's drawing inlined (cycles reported)
```

A `◆Name` finds its drawing in a `## ◆Name` section of the same file, then `Name.oph` next to the file
(case, `-` and `_` ignored, so `chat-view.oph` is ◆ChatView's), then the project's `layouts/`, then the
component library's `layouts/library.oph`. `ophanic parse` marks the ones it finds
(`"ref": {"drawing": "chat-view.oph"}`). Write `◆Name ▸` to say a box has a drawing of its own:
the overview shows it that way, and `ophanic check` flags a `▸` whose drawing doesn't exist.

`ophanic edit chat.outline 'move ◆People left of ◆Inbox'` moves that box and redraws, and `undo` puts it back.
`ophanic tell chat.outline` turns the settled outline into build instructions.

In an outline, `Sidebar >` draws Sidebar collapsed, and `ophanic draw outline.txt --split layouts/`
writes the parent plus one `Name.oph` per `>` box from its indented children: a big outline becomes a
set of linked files. `@detail:Name` (SPEC.md, Level of Detail) draws one component closer, with
`key: value` annotations under it for what a character grid can't say:

```
@detail:Image
┌────────────────────────────┐
│            🖼              │
└────────────────────────────┘
aspect: 16:9
border-radius: 8px
```

## Claude Code Plugin

Slash commands: `/ophanic:library`, `/ophanic:dupes`, `/ophanic:check`, `/ophanic:draw`, `/ophanic:see`,
`/ophanic:zoom`, `/ophanic:atlas`, `/ophanic:query`, `/ophanic:generate`, `/ophanic:keep-in-repo`, `/ophanic:tokens`,
`/ophanic:figma` and `/ophanic:diagram` (reverse). The hooks do the library work on their own: on any prompt that
asks to build, add, change or fix something, they build or refresh the index (into `~/.cache/ophanic/`,
or `layouts/` if the project keeps it there) and hand the model the components ranked by the prompt,
led by any related ones that look built twice; after the model writes a `.tsx`/`.jsx` file, they check
every component in it, exported or local, against what exists. Plugin 1.6.0 (ophanic 1.3.0).

The `/diagram` command generates layout diagrams from your codebase.

### Usage

```
/diagram src/pages/Dashboard.tsx
```

This will:
1. Analyze the React component and its CSS
2. Generate an Ophanic diagram showing the layout structure
3. Display it in your terminal

### Example Output

```
# Dashboard

@desktop
┌────────────────────────────────────────────────────────────────────────────┐
│┌─────────────────────┐ ┌─────────────────────────┐ ┌──────────────────────┐│
││ ◆SchedulePanel      │ │ Dashboard | overview    │ │ ◆ChatWidget          ││
│└─────────────────────┘ └─────────────────────────┘ └──────────────────────┘│
└────────────────────────────────────────────────────────────────────────────┘
```

## File Format

Ophanic files (`.oph`) use box-drawing characters to define layouts:

```
# PageName

@desktop
┌────────────────────────────────────────────┐
│┌──────────┐ ┌─────────────────────────────┐│
││ Sidebar  │ │ Main Content                ││
│└──────────┘ └─────────────────────────────┘│
└────────────────────────────────────────────┘

@mobile
┌────────────────────┐
│ Sidebar            │
├────────────────────┤
│ Main Content       │
└────────────────────┘

## ◆Sidebar
@default
┌────────────────┐
│ ◆NavLinks      │
│ ◆UserProfile   │
└────────────────┘
```

Key elements:
- `# Title` — Document title
- `@breakpoint` — Responsive breakpoint (desktop, tablet, mobile, or custom)
- `◆ComponentName` — Reference to a component
- `## ◆ComponentName` — Component definition section
- `◆ComponentName ▸` — the component has a drawing of its own (a section, `ComponentName.oph`, or the library's)
- `@detail:ComponentName` — a closer drawing of one component, with `key: value` annotations under it
- Box proportions are determined by character widths

## Documentation

- [SPEC.md](SPEC.md) — Full concept specification
- [doc/what-we-tried.md](doc/what-we-tried.md) — Every Ophanic bet from December 28, 2026: what held up, what didn't, and what we changed
- [ab-test/RESULTS.md](ab-test/RESULTS.md) — A/B pilot: one run, one model, self-judged, unequal specs (a pilot, not a result)

## Development

```bash
# Run tests
cd ophanic
pytest

# Run specific test file
pytest tests/test_parser.py -v
```

## License

[Hippocratic License 3.0](LICENSE.md) — An ethical open source license.
