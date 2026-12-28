# Ophanic

*Named for the Ophanim — the "wheels within wheels" covered in eyes. Nested structures that see.*

**A layout specification language that LLMs can actually see.**

Your model can't see the UI it's building. It reads a sea of `<div>`s and guesses. Ophanic gives it the layout as text it can read at a glance, boxes drawn in Unicode, and it builds from what it saw:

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

The model writes the tree, and Ophanic draws the boxes exact to the character and checks that they parse, so nobody counts columns. The drawing is the plan you agree on before a line of code exists, and the spec the model builds from after. A human sees "the sidebar's on the wrong side" at a glance. Nobody reads a 400-word layout plan.

**It's a Claude Code plugin that gets used without being asked.** Most plugins sit there until you invoke them. Ophanic's hooks put "draw the structure first" in front of the model every session. Measured on Haiku: without the hook it drew on **0 of 50** structure tasks, and with it on **31–61%**. That covers UIs, and also plans, org charts, codebases and triage: anything where you have to keep track of how things relate hierarchically or spatially.

**It knows what you've already built, and it reuses it.** Every codebase has three message cards because nobody remembered the first two. Ophanic indexes the UI components a project already has (name, file, props, a one-line purpose, how many places import it), puts the part of that list that fits the prompt in front of the model whenever a prompt is about UI (the generic building blocks always, then whatever the prompt is about), and the model draws with `◆MessageItem` instead of inventing `◆MessageCard`. When it writes a new component anyway, the plugin catches it on the spot: "◆ChatBubble (src/components/ChatBubble.tsx) looks like the same thing. Reuse it unless there's a reason," with the import and the props to pass. And it finds the ones already built twice: `ophanic dupes` groups the lookalikes and names the keeper (the most imported). Nobody has to know any of this exists: the plugin builds the index on its own, outside your repo, the first time a prompt touches UI. On Babelr: 159 components from 132 files, indexed in under a second.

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

LLMs are bad at frontend layout. Not because they can't write CSS — they can. They're bad because they **can't see what they're building**. Layout is a spatial problem, and LLMs think in text.

## The Solution

What if the spec *is* the layout?

```
┌─────────────────────────────────────────────┐
│ ◆Navbar                                     │
├────────────┬────────────────────────────────┤
│ ◆Sidebar   │ ◆ContentArea                   │
└────────────┴────────────────────────────────┘
```

Fixed-width Unicode box-drawing characters encode proportional spatial relationships in plain text. An LLM can read and write this natively — no spatial reasoning required.

## Status

**Core toolchain complete.** Parser, React adapter, reverse adapter, and Figma import are functional.

- [x] Parser — read box-drawing characters, emit layout IR
- [x] React adapter — generate components from IR
- [x] Reverse adapter — generate diagrams from existing React/CSS
- [x] Figma import — generate diagrams from design files (no automated tests yet)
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
