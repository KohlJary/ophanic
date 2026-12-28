---
description: Map a full-stack app as linked Ophanic drawings (sitemap, page views, endpoints, call trees), or trace one signal end to end
argument-hint: "[ROOT] [--out DIR] [--fresh] | trace QUERY [--full]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/bin/ophanic:*), Read, Glob
---

Build (or refresh) the project's atlas: every page and how you get there, each page's components with
the endpoint each button or form hits, each endpoint's middleware and handler, and each handler's calls
down to the stores and broadcasts it touches. The drawings link by `◆Name ▸`: start at
`sitemap.oph` and zoom in. `atlas.json` holds the whole graph with file:line.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/bin/ophanic" atlas $ARGUMENTS
```

With `trace QUERY` (a component, a button's text, a function, or `METHOD /path`), it prints one
signal's whole path: page, component, element, handler, client call, endpoint, server call tree,
store, broadcast, and who hears the broadcast.

Show the user the summary or the trace as printed (it's a drawing; keep it in a code block). Say
plainly what landed in "unresolved": those are links the atlas couldn't prove and didn't guess.
Before changing shared code, use /ophanic:query impact NAME.

If the command prints "Ophanic's tools need Python", or python3 is missing, tell the user that one line and stop.
