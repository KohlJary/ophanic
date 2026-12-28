# Ophanic Plugin for Claude Code

Draw UI layouts as Unicode box diagrams before building them, and keep the drawings as the project's map of its interface.

## Installation

```bash
claude plugin marketplace add /path/to/ophanic   # or KohlJary/ophanic
claude plugin install ophanic@ophanic
```

You also need the CLI on your PATH: `pipx install git+https://github.com/KohlJary/ophanic.git`.

## What's in it

- **`draw-first` skill**: draw a UI before building it, agree on the drawing, build from it, and keep it in `layouts/` as the map of the interface.
- **`lay-it-out` skill**: the same idea for everything that isn't a UI. Plans and epics, a system's parts, a triage, who relates to whom: drawn as boxes, where containment, adjacency and width carry the meaning, instead of a flat list. Text is all you need, if it's arranged.
- **Nudges (hooks)**: skills only help if the model reaches for them. At session start, one line says the two skills exist and when to use them. On each prompt, a line appears only when the prompt smells like a UI or a structure problem (layout, mockup, dashboard; organize, triage, orphan, roadmap), pointing at the right skill. Silent otherwise, never blocks. Source: `hooks/nudge.py`.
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
