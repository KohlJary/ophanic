"""ophanic atlas on a small synthetic full-stack app: a Fastify server (routes with a
prefix, a preHandler, a handler calling a store and a broadcast, a dynamic route
path), a React client (a fetch wrapper, a hook, a prop-passed handler, a registry
view, a websocket subscription) and a dynamic URL that must land in unresolved."""
import json
import os
import shutil
import time
from pathlib import Path

import pytest

from ophanic.atlas import Graph, make
from ophanic.atlas.graph import render_trace
from ophanic.atlas.queries import run
from ophanic.cli import main
from ophanic.parser import parse

FIXTURE = Path(__file__).parent / "fixtures" / "atlas_app"


@pytest.fixture()
def app(tmp_path):
    dest = tmp_path / "atlas_app"
    shutil.copytree(FIXTURE, dest)
    return dest


@pytest.fixture()
def built(app, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    out = app / "layouts" / "atlas"
    data, stats = make(app, out)
    return app, out, data, Graph(data)


def eps(data):
    return {n["name"] for n in data["nodes"] if n["kind"] == "endpoint"}


def test_routes_with_prefixes_and_middleware(built):
    _, _, data, g = built
    assert {"POST /channels/:channelId/messages", "GET /channels/:channelId/messages",
            "DELETE /admin/messages/:id", "GET /admin/stats", "GET /admin/health-check"} <= eps(data)
    post = g.nodes["ep:POST /channels/:channelId/messages"]
    assert post["file"] == "server/src/routes/messages.ts" and post["line"] == 5
    assert any("requireAuth" in m for m in post["middleware"])
    handler = g._handler(post["id"])
    assert g.where(handler).startswith("server/src/routes/messages.ts:")


def test_client_calls_resolve_through_the_wrapper_and_the_hook(built):
    _, _, data, g = built
    hits = {(e["from"], e["to"]) for e in data["edges"] if e["kind"] == "hits"}
    assert ("fn:client/src/api.ts#sendMessage", "ep:POST /channels/:channelId/messages") in hits
    # the /api base is stripped, the wrapper's param filled in, the method from the options
    assert ("fn:client/src/api.ts#deleteMessage", "ep:DELETE /admin/messages/:id") in hits
    assert ("fn:client/src/api.ts#listMessages", "ep:GET /channels/:channelId/messages") in hits
    via = next(e for e in data["edges"] if e["kind"] == "hits" and e["from"].endswith("#sendMessage"))["via"]
    assert via == ["fn:client/src/api.ts#request"]


def test_dynamic_url_and_dynamic_route_are_unresolved_not_guessed(built):
    _, _, data, _ = built
    views = data["unresolved"]["views"]
    assert any(u["file"] == "client/src/api.ts" and u["line"] == 25 and "never resolved" in u["why"] for u in views)
    assert not any(e["kind"] == "hits" and "loadAnything" in e["from"] for e in data["edges"])
    ends = data["unresolved"]["endpoints"]
    assert any(u["what"] == "GET computed" and u["why"] == "dynamic route path" for u in ends)


def test_store_broadcast_and_subscriber(built):
    _, _, data, g = built
    out = {(e["from"], e["to"], e["kind"]) for e in data["edges"]}
    assert ("fn:server/src/messages.ts#createMessage", "store:db:messages", "touches") in out
    assert ("fn:server/src/messages.ts#createMessage", "ws:message:created", "emits") in out
    assert ("ws:message:created", "fn:client/src/useChat.ts#useChat", "handled_by") in out
    op = next(e["op"] for e in data["edges"] if e["to"] == "store:db:messages" and e["from"].endswith("#createMessage"))
    assert op == "insert"


def test_pages_registry_navigation(built):
    _, _, data, g = built
    pages = {n["id"] for n in data["nodes"] if n["kind"] == "page"}
    assert pages == {"page:root:/", "page:View:settings"}
    assert any(e["kind"] == "navigates" and e["from"] == "page:root:/" and e["to"] == "page:View:settings"
               for e in data["edges"])
    assert "page:root:/" in g.nodes["fn:client/src/Composer.tsx#Composer"]["pages"]


def test_trace_end_to_end(built):
    _, _, _, g = built
    text = render_trace(g, g.trace("Send"), "Send")
    order = ["App (root)", "◆ ChatPage", "◆ Composer", '▢ button "Send"', "Composer.submit()",
             "via prop onSend useChat.send()", "⇒ POST /channels/:channelId/messages", "(through sendMessage() → request())",
             "createMessage()", "db insert messages", "ws:message:created heard by useChat() in ChatPage"]
    pos = [text.find(s) for s in order]
    assert all(p >= 0 for p in pos), (order, pos, text)
    assert pos == sorted(pos), text


def test_drawings_link_and_parse(built):
    _, out, _, _ = built
    names = {p.stem for p in out.glob("*.oph")}
    assert {"sitemap", "endpoints", "Page_root", "Page_View_settings",
            "EP_POST_channels_channelId_messages", "H_POST_channels_channelId_messages"} <= names
    site = (out / "sitemap.oph").read_text()
    assert "◆Page_root ▸" in site and "◆Page_View_settings ▸" in site
    page = (out / "Page_root.oph").read_text()
    assert "◆EP_POST_channels_channelId_messages ▸" in page and "onClick → POST /channels/:channelId/messages" in page
    ep = (out / "EP_POST_channels_channelId_messages.oph").read_text()
    assert "◆H_POST_channels_channelId_messages ▸" in ep and "◆Page_root ▸" in ep
    h = (out / "H_POST_channels_channelId_messages.oph").read_text()
    assert "createMessage()" in h and "db insert messages" in h and "ws:message:created" in h
    for p in out.glob("*.oph"):
        assert parse(p.read_text()).breakpoints, p.name
    # every ◆X ▸ resolves to X.oph next to it, and no link wrapped away from its ▸
    import re
    for p in out.glob("*.oph"):
        for ln in p.read_text().splitlines():
            for mt in re.finditer(r"◆((?:Page|EP|H)_[A-Za-z0-9_]+)( ▸)?", ln):
                assert mt.group(2) or mt.group(1) == p.stem, (p.name, ln)
    for p in out.glob("*.oph"):
        for ref in re.findall(r"◆([A-Za-z0-9_]+) ▸", p.read_text()):
            assert ref in names, (p.name, ref)


def test_update_reads_only_what_changed(built):
    app, out, _, _ = built
    f = app / "server" / "src" / "messages.ts"
    f.write_text(f.read_text().replace("encrypt(text)", "encrypt(text.trim())"))
    _, stats = make(app, out, drawings=False)
    assert stats["read"] == 1 and stats["cached"] == stats["files"] - 1


# ---- queries --------------------------------------------------------------------

def test_query_impact(built):
    _, _, _, g = built
    data, text = run(g, "impact", ["createMessage"])
    up, down = data["upstream"], data["downstream"]
    assert "page:root:/" in up["page"]
    assert any("Composer.tsx:12:button" in e for e in up["element"])
    assert "ep:POST /channels/:channelId/messages" in up["endpoint"]
    assert "store:db:messages" in down["store"] and "ws:message:created" in down["event"]
    assert "fn:client/src/useChat.ts#useChat" in down["listener"]
    assert "◆Impact" in text and "◆Page_root ▸" in text and parse(text).breakpoints


def test_query_who_calls_who_hits_what_does_path(built):
    _, _, _, g = built
    d, t = run(g, "who-calls", ["encrypt"])
    assert d["callers"]["calls"] == ["fn:server/src/messages.ts#createMessage"]
    d, t = run(g, "who-hits", ["POST /channels/:channelId/messages"])
    assert "fn:client/src/api.ts#sendMessage" in d["functions"] and "page:root:/" in d["pages"]
    assert any("Composer.tsx:12" in e for e in d["elements"])
    d, t = run(g, "what-does", ["Composer"])
    assert "POST /channels/:channelId/messages" in t
    d, t = run(g, "path", ["Composer", "store:db:messages"])
    assert d["path"][0] == "fn:client/src/Composer.tsx#Composer" and d["path"][-1] == "store:db:messages"
    assert "ep:POST /channels/:channelId/messages" in d["path"]


def test_query_orphans(built):
    _, _, data, g = built
    d, text = run(g, "orphans", [])
    by = {(o["category"], o["name"]): o for o in d["orphans"]}
    assert by[("file", "Orphan.tsx")]["confidence"] == "high"
    assert by[("file", "unused.ts")]["confidence"] == "high"
    assert by[("css-class", ".unused-class")]["confidence"] == "high"
    assert by[("ws-event", "ws:message:deleted")]["confidence"] == "high"
    assert ("ws-event", "ws:message:removed") in by          # emitted, nobody listens
    assert by[("endpoint", "POST /channels/:channelId/notes")]["confidence"] == "high"
    assert by[("endpoint", "GET /admin/health-check")]["confidence"] == "low"  # outside callers
    assert ("api-wrapper", "neverUsedWrapper") in by
    # reached things aren't orphans: the registry view, the middleware, the hook
    names = {o["name"] for o in d["orphans"]}
    assert not names & {"SettingsView", "requireAuth", "registerView", "useChat", "encrypt", "createMessage"}
    assert ("css-class", ".send-btn") not in by
    assert "◆Orphans" in text and parse(text).breakpoints


def test_query_refactor_finders(built):
    _, _, _, g = built
    d, t = run(g, "dupes-flow", [])
    pair = {d["findings"][0]["a"], d["findings"][0]["b"]}
    assert pair == {"ep:POST /channels/:channelId/messages", "ep:POST /channels/:channelId/notes"}
    assert d["findings"][0]["suggest"] and "blast" in d["findings"][0]
    d, t = run(g, "hotspots", [])
    assert d["findings"] and d["findings"][0]["suggest"]
    assert any(f["id"].endswith("#createMessage") for f in d["findings"])
    d, t = run(g, "layer-leaks", [])
    cyc = [f for f in d["findings"] if f["kind"] == "import-cycle"]
    assert cyc and set(cyc[0]["files"]) == {"client/src/cycleA.ts", "client/src/cycleB.ts"}
    for kind in ("dupes-flow", "hotspots", "layer-leaks"):
        assert parse(run(g, kind, [])[1]).breakpoints


def test_cli(built, capsys, monkeypatch):
    app, out, _, _ = built
    monkeypatch.chdir(app)
    assert main(["atlas", "-q"]) == 0
    assert main(["atlas", "trace", "Send"]) == 0
    assert "POST /channels/:channelId/messages" in capsys.readouterr().out
    assert main(["query", "impact", "createMessage", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["target"].endswith("#createMessage")
    assert main(["atlas", "query", "orphans", "--confidence", "high"]) == 0
    assert "Orphan.tsx" in capsys.readouterr().out


# ---- hooks ------------------------------------------------------------------------

def hook(event, data):
    from ophanic.atlas import hooks
    t = time.perf_counter()
    out = hooks.context(event, data)
    return out, (time.perf_counter() - t) * 1000


def test_pre_edit_hook(built):
    app, _, _, _ = built
    f = str(app / "server" / "src" / "messages.ts")
    out, ms = hook("pre", {"tool_input": {"file_path": f}, "session_id": "s1", "cwd": str(app)})
    assert out.startswith("You're editing createMessage() (server/src/messages.ts:4)")
    assert "UI elements" in out and "POST /channels/:channelId/messages" in out and "db messages" in out
    assert "ophanic query impact" in out
    assert ms < 500
    again, _ = hook("pre", {"tool_input": {"file_path": f}, "session_id": "s1", "cwd": str(app)})
    assert again == ""                                    # once per file per session
    other, _ = hook("pre", {"tool_input": {"file_path": f}, "session_id": "s2", "cwd": str(app)})
    assert other
    assert hook("pre", {"tool_input": {"file_path": str(app / "README.md")}, "session_id": "s1"})[0] == ""
    new = app / "server" / "src" / "brand-new.ts"
    assert hook("pre", {"tool_input": {"file_path": str(new)}, "session_id": "s1"})[0] == ""


def test_prompt_hook(built):
    app, _, _, _ = built
    out, _ = hook("atlas", {"prompt": "rename createMessage to postMessage", "session_id": "s", "cwd": str(app)})
    assert "createMessage()" in out and "POST /channels/:channelId/messages" in out
    out, _ = hook("atlas", {"prompt": "what breaks if I change `POST /channels/:channelId/messages`?", "cwd": str(app)})
    assert "POST /channels/:channelId/messages" in out
    out, _ = hook("atlas", {"prompt": "let's clean up dead code", "cwd": str(app)})
    assert "high-confidence orphans" in out and "ophanic query orphans" in out
    assert hook("atlas", {"prompt": "make the button blue", "cwd": str(app)})[0] == ""


def test_session_hook_and_log(built, tmp_path):
    app, out, _, _ = built
    line, _ = hook("session", {"cwd": str(app), "session_id": "s9"})
    assert line.startswith("This project has an Ophanic atlas (2 pages, 6 endpoints")
    from ophanic.library.auto import cache_dir
    log = cache_dir(app) / "atlas-hooks.log"
    recs = [json.loads(x) for x in log.read_text().splitlines()]
    assert any(r["event"] == "session" and r["session"] == "s9" for r in recs)
    shutil.rmtree(out)
    assert hook("session", {"cwd": str(app)})[0] == ""


def test_prompt_hook_builds_into_the_cache(app, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache2"))
    out, _ = hook("atlas", {"prompt": "refactor createMessage", "cwd": str(app), "session_id": "x"})
    assert "createMessage()" in out
    assert not (app / "layouts").exists()
    from ophanic.library.auto import cache_dir
    assert (cache_dir(app) / "atlas" / "atlas.json").is_file()
