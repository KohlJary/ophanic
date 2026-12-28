---
description: Keep the component index in the repo (layouts/, in git) instead of a cache
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/ophanic:*), Read, Write, Glob
---

Keep this project's component index in the repo from now on (the same code as
`ophanic library --keep-in-repo`).

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" library --keep-in-repo
```

That writes `library = "repo"` to `.ophanic.toml` at the project root and writes
`layouts/library.json`, `layouts/library.md` and `layouts/library-dupes.md`. From then on the
automatic index refreshes those files in place. The writes are deterministic, so a refresh with nothing
changed leaves git clean.

Tell the user what was written and that they can commit it, so the team reviews new components and the
duplicates report in pull requests.

If the command prints "Ophanic's tools need Python", or python3 is missing, tell the user that one line and stop.
