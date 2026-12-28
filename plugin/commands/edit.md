---
description: Change a drawing by saying what moves (move, swap, add, remove, size, undo) instead of drawing it again
argument-hint: "<outline file> <what to change, in commands or plain words>"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/ophanic:*), Read, Write, Glob
---

Change an outline and redraw it (the same code as `ophanic edit`): `$ARGUMENTS`.

If the change is in plain words, turn it into commands yourself: `move X left of Y` (also right of,
above, below, into), `add X above Y`, `remove X`, `swap X Y`, `rename X to Y`, `size X 2` (its share
of its row), `text X | line`, `undo`. `@phone remove X` changes one breakpoint only.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" edit <outline-file> 'move ◆People left of ◆Inbox; size ◆People 2' -o layouts/<view>.oph
```

Show the new drawing and keep going until the user says yes. Don't build the page before that. A bad
command changes nothing and the error names the boxes there are.

If the command prints "Ophanic's tools need Python", or python3 is missing, tell the user that one line and stop.
