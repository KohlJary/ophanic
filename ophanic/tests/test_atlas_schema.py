"""Tables in the atlas: keys read from Drizzle and from SQL in strings, what a delete does
through them, and the columns that act like keys without being declared."""
from pathlib import Path

import pytest

from ophanic.atlas import Graph, make
from ophanic.atlas.queries import run
from ophanic.atlas.schema import fallout, split_column, undeclared
from ophanic.parser import parse

FIXTURE = Path(__file__).parent / "fixtures" / "atlas_db"


@pytest.fixture(scope="module")
def g(tmp_path_factory):
    data, _ = make(FIXTURE, tmp_path_factory.mktemp("atlas"), drawings=False, orphans=False)
    return Graph(data)


def keys(g):
    return {(e["from"][9:], e["col"], e["to"][9:], e["on_delete"]) for e in g.data["edges"] if e["kind"] == "references"}


def test_every_declared_key_with_its_delete_rule(g):
    assert keys(g) == {
        ("users", "invitedBy", "users", "set null"), ("threads", "ownerId", "users", "cascade"),
        ("posts", "threadId", "threads", "cascade"), ("posts", "authorId", "users", "no action"),
        ("reads", "threadId", "threads", "no action"), ("cards", "board_id", "boards", "cascade"),
        ("cards", "id", "users", "set null"), ("boards", "thread_id", "threads", "set null"),
    }


def test_columns_and_lines(g):
    boards = g.nodes["store:db:boards"]
    assert [c["key"] for c in boards["columns"]] == ["id", "user_id", "kind", "thread_id", "rank"]
    assert boards["columns"][1]["l"] == 8
    owner = g.nodes["store:db:threads"]["columns"][1]
    assert owner["req"] and owner["fk"] == "users.id" and owner["name"] == "owner_id"


def test_sql_and_drizzle_names_are_one_table(g):
    assert "store:db:thread_posts" not in g.nodes
    ops = {e["op"] for e in g.inc["store:db:posts"] if e["kind"] == "touches"}
    assert ops == {"select"}
    assert len([e for e in g.inc["store:db:posts"] if e["kind"] == "touches"]) == 5
    assert any(e["op"] == "join" for e in g.inc["store:db:users"] if e["kind"] == "touches")


def test_fallout_follows_cascades_and_says_what_blocks(g):
    f = fallout(g, "store:db:users")
    assert [t[9:] for t in f["dead"]] == ["threads", "posts"]
    blocked = {(r["table"][9:], r["col"]): r["may_clear"] for r in f["blocked"]}
    # a post by the deleted user might sit in someone else's thread; reads never die on their own
    assert blocked == {("posts", "authorId"): True, ("reads", "threadId"): False}
    assert {(r["table"][9:], r["col"]) for r in f["nulled"]} == {("users", "invitedBy"), ("cards", "id"), ("boards", "thread_id")}


def test_undeclared_links_carry_their_evidence(g):
    u = {(x["table"][9:], x["col"]): x for x in undeclared(g)}
    assert u[("posts", "context")]["why"] == "compared"
    assert u[("posts", "context")]["to"] == "store:db:threads"
    assert u[("posts", "context")]["at"] == ["src/app.ts:20"]
    assert u[("boards", "user_id")]["why"] == "named" and u[("boards", "user_id")]["to"] == "store:db:users"
    assert u[("posts", "replyTo")]["why"] == "shared" and u[("posts", "replyTo")]["to"] == "store:db:posts"
    assert set(u) == {("posts", "context"), ("posts", "replyTo"), ("boards", "user_id")}


def test_names_resolve_either_way(g):
    assert split_column(g, "thread_posts.thread_id") == ("store:db:posts", "threadId")
    assert split_column(g, "posts") == ("store:db:posts", None)
    assert split_column(g, "posts.nope") == (None, None)


def test_queries_draw_and_reach_the_endpoints(g):
    data, text = run(g, "impact", ["threads.id"])
    assert "ep:DELETE /threads/:id" in data["upstream"]["endpoint"] and "ep:GET /posts" in data["upstream"]["endpoint"]
    assert "FAILS" in text and "reads.threadId" in text and "posts.context" in text
    parse(text)
    for args in ([], ["posts"], ["boards"]):
        _, text = run(g, "relations", args)
        parse(text)
    assert "error" in run(g, "relations", ["nope"])[0]


def test_the_session_hint_says_the_tables_are_there(tmp_path, monkeypatch):
    import shutil
    from ophanic.atlas import atlas_dir, hooks
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    app = tmp_path / "shop"
    shutil.copytree(FIXTURE, app)
    (app / ".git").mkdir()
    make(app, atlas_dir(app, auto=True), drawings=False, orphans=False)
    assert "knows 6 database tables" in hooks.session({"cwd": str(app)})
