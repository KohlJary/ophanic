# Ophanic Plugin for Claude Code

Draw UI layouts as Unicode box diagrams before building them, and keep the drawings as the project's map of its interface.

## Installation

```bash
claude plugin marketplace add /path/to/ophanic   # or KohlJary/ophanic
claude plugin install ophanic@ophanic
```

That's all: the plugin carries its own copy of the tools (`lib/`, pure Python), so it only needs
`python3`. If `ophanic` 1.3 or later is on your PATH, it uses that instead.

## What's in it

- **`draw-first` skill**: draw a UI before building it, agree on the drawing, build from it, and keep it in `layouts/` as the map of the interface.
- **`lay-it-out` skill**: the same idea for everything that isn't a UI. Plans and epics, a system's parts, a triage, who relates to whom: drawn as boxes, where containment, adjacency and width carry the meaning, instead of a flat list. Text is all you need, if it's arranged.
- **Nudges (hooks)**: skills only help if the model reaches for them. At session start, one line: lay out anything with structure (lay-it-out), and draw a new view, page or panel or a layout change before building it (draw-first); adding to an existing view doesn't need a drawing. On a prompt, the draw-first line only for a new view or a layout change, the lay-it-out line on a structure problem. Silent otherwise, never blocks. Source: `hooks/nudge.py`, the triggers in `hooks/gate.py`.
- **The component library, without asking**: on any prompt that asks to build, add, change or fix
  something (questions, git chores and chatter excepted; no keyword list), in a project with UI code,
  the hook builds or refreshes an index of the components the project already has (into
  `~/.cache/ophanic/`, never your repo unless you choose `/ophanic:keep-in-repo`) and puts the ones
  most related to the prompt in front of the model, led by a heads-up about related components that
  look built more than once (silent when none relates; each group once per session). The library and
  the atlas share one injection of about 4k characters. After a Write or Edit of a `.tsx`/`.jsx` file,
  it says when a new component, exported or a helper local to the file, looks like one that already
  exists. A project too big to scan in about two seconds gets one line pointing at `/ophanic:library`
  instead.
- **`/ophanic:see`**: eyes. Renders the page you built in headless Chromium and shows it as a tile
  map, Dwarf Fortress style (one glyph per component, `.` for floor), with a legend and notices; given
  the drawing, it lists the differences in plain words. Needs Chromium or Chrome on the machine.
- **Commands**: `/ophanic:library`, `/ophanic:dupes`, `/ophanic:check`, `/ophanic:draw`, `/ophanic:see`,
  `/ophanic:zoom`, `/ophanic:generate`, `/ophanic:keep-in-repo`, `/ophanic:tokens`, `/ophanic:figma`. Each runs the same
  code as the CLI command of the same name (`bin/ophanic`, then Claude presents the result).
- **`/diagram` command** and **`ophanic` agent**: diagrams from existing React components. `reverse` isn't reliable on complex components yet; they say so and fall back to drawing by hand.

## Usage

### /diagram Command

```bash
# Generate diagram from a React component
/diagram src/pages/Dashboard.tsx

# Specify output file
/diagram src/pages/Chat.tsx -o layouts/chat.oph

# Custom width
/diagram src/components/Layout.tsx --width 100
```

### Ophanic Agent

The agent can be invoked for complex layout tasks:
- Batch diagram generation
- Responsive design planning
- Round-trip editing (diagram ↔ code)

## License

MIT
