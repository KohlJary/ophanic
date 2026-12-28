"""The library without anyone asking: cache or repo, staleness, what the
prompt hook says, once-per-session heads-ups, and the new-component catch."""
import json
import os
import time

from ophanic.cli import main
from ophanic.library import auto
from ophanic.library.rank import HEADER
from ophanic.library.core import LIBRARY_JSON


def bump(path):
    t = time.time() + 5
    os.utime(path, (t, t))


# ---- where the index lives ----------------------------------------------------

def test_cache_by_default_outside_the_repo(app, tmp_path):
    ctx = auto.prompt_context(app, "s")
    assert "src/components/\n" in ctx and "\n◆Button props: " in ctx
    cdir = auto.cache_dir(app)
    assert cdir.parent == tmp_path / "cache" / "ophanic"
    assert (cdir / LIBRARY_JSON).is_file() and (cdir / "library.md").is_file()
    assert not (app / "layouts").exists()            # nothing in the repo uninvited


def test_prefers_layouts_when_it_exists(app, capsys):
    main(["library", "-q"])
    capsys.readouterr()
    auto.prompt_context(app, "s")
    assert not (auto.cache_dir(app) / LIBRARY_JSON).exists()
    assert auto.index_dir(app) == app / "layouts"


def test_repo_mode_writes_layouts_and_dupes(app):
    (app / ".ophanic.toml").write_text('library = "repo"\n')
    auto.prompt_context(app, "s")
    assert (app / "layouts" / LIBRARY_JSON).is_file()
    assert (app / "layouts" / "library-dupes.md").is_file()
    assert not (auto.cache_dir(app) / LIBRARY_JSON).exists()


def test_repo_mode_refresh_with_nothing_changed_is_zero_diff(app):
    (app / ".ophanic.toml").write_text('library = "repo"\nlibrary_dir = "ui-index"\n')
    auto.prompt_context(app, "s")
    out = app / "ui-index"
    before = {p.name: p.read_bytes() for p in out.iterdir()}
    bump(app / "src" / "components" / "Button.tsx")    # stale by mtime, same content
    lib, status, _ = auto.ensure(app)
    assert status == "built"
    assert before == {p.name: p.read_bytes() for p in out.iterdir()}
    assert auto.ensure(app)[1] == "fresh"              # and fresh again after


def test_keep_in_repo_writes_the_config(app, capsys):
    code = main(["library", "--keep-in-repo", "-q"])
    assert code == 0
    assert 'library = "repo"' in (app / ".ophanic.toml").read_text()
    assert auto.settings(app)["mode"] == "repo"
    assert (app / "layouts" / "library-dupes.md").is_file()
    main(["library", "--keep-in-repo", "-q"])         # idempotent: one line, not two
    assert (app / ".ophanic.toml").read_text().count("library =") == 1


# ---- staleness -----------------------------------------------------------------

def test_stale_on_newer_file_added_file_and_removed_file(app):
    auto.prompt_context(app, "s")
    assert auto.ensure(app)[1] == "fresh"
    bump(app / "src" / "components" / "Card.tsx")
    assert auto.ensure(app)[1] == "built"
    assert auto.ensure(app)[1] == "fresh"
    (app / "src" / "components" / "New.tsx").write_text("export const New = () => <div />;\n")
    lib, status, _ = auto.ensure(app)
    assert status == "built" and lib.get("New") is not None
    (app / "src" / "components" / "New.tsx").unlink()
    lib, status, _ = auto.ensure(app)
    assert status == "built" and lib.get("New") is None


def test_too_big_skips_the_scan_and_says_one_line(app):
    ctx = auto.prompt_context(app, "s", budget_ms=1)
    assert ctx == "This project's components aren't indexed yet: run /ophanic:library " \
                  "(or `ophanic library src`) once to index 10 files."
    assert not (auto.cache_dir(app) / LIBRARY_JSON).exists()


def test_no_ui_source_says_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    (tmp_path / "proj" / ".git").mkdir(parents=True)
    (tmp_path / "proj" / "main.py").write_text("print('hi')\n")
    assert auto.prompt_context(tmp_path / "proj", "s") == ""


# ---- what the prompt gets --------------------------------------------------------

def test_prompt_context_leads_with_heads_up_then_reuse_line(app):
    ctx = auto.prompt_context(app, "s1")
    lines = ctx.splitlines()
    assert lines[0].startswith("Heads up: these look like the same component built more than once: "
                               "◆MessageItem (src/components/MessageItem.tsx) / ◆ChatBubble")
    assert "Reuse the keeper (◆MessageItem, imported 1×)" in lines[0]
    assert "`import { MessageItem }` from src/components/MessageItem.tsx (a named export" in lines[0]
    assert "props: message: Message, onReply?: () => void" in lines[0]   # required first, with types
    assert lines[1] == auto.REUSE_LINE
    assert lines[2] == HEADER
    assert lines[3] == "src/components/"


def test_heads_up_once_per_session(app):
    assert "Heads up" in auto.prompt_context(app, "s1")
    assert "Heads up" not in auto.prompt_context(app, "s1")
    assert "Heads up" in auto.prompt_context(app, "s2")


def test_index_is_capped_with_a_dropped_count(app):
    auto.ensure(app)
    lib = auto.load_library(auto.cache_dir(app) / LIBRARY_JSON)
    text = auto.capped_index(lib, cap=300)
    assert len(text) < 300 + 200
    assert text.splitlines()[-1].startswith("(+") and "more components not shown" in text
    shown = sum(1 for ln in text.splitlines() if ln.startswith("◆"))
    assert f"(+{11 - shown} more" in text
    assert "more components not shown" not in auto.capped_index(lib)   # 11 fit in 4k


def test_hook_cli_prompt(app, capsys, monkeypatch):
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"cwd": str(app), "session_id": "x"})))
    assert main(["hook", "prompt"]) == 0
    assert "◆Button" in capsys.readouterr().out


# ---- the new-component catch -------------------------------------------------------

BUBBLE = """import Avatar from './Avatar';
import { Button } from './Button';
export function MessageCard({ message, onReply }: { message: { id: string }; onReply?: () => void }) {
  return <div><Avatar src={message.id} /><p>{message.id}</p><Button label="Reply" onPress={() => onReply?.()} /></div>;
}
"""


def test_post_write_catches_a_rebuilt_component(app):
    auto.ensure(app)
    f = app / "src" / "components" / "MessageCard.tsx"
    f.write_text(BUBBLE)
    t = time.perf_counter()
    ctx = auto.post_write_context(f)
    took = time.perf_counter() - t
    assert ctx.startswith("You just created ◆MessageCard; ◆MessageItem (src/components/MessageItem.tsx) "
                          "looks like the same thing") or \
        ctx.startswith("You just created ◆MessageCard; ◆ChatBubble (src/components/ChatBubble.tsx) looks like the same thing")
    assert "Reuse it unless there's a reason, and say the reason. To reuse it: `import { " in ctx
    assert "(a named export, not default); props: message: Message" in ctx
    assert took < 0.2


def test_post_write_silent_for_known_unrelated_or_non_component_files(app):
    auto.ensure(app)
    assert auto.post_write_context(app / "src" / "components" / "MessageItem.tsx") == ""   # already indexed
    f = app / "src" / "components" / "Clock.tsx"
    f.write_text("export function Clock({ tz }: { tz: string }) { return <time>{tz}</time>; }\n")
    assert auto.post_write_context(f) == ""
    g = app / "src" / "util.ts"
    g.write_text("export const x = 1;\n")
    assert auto.post_write_context(g) == ""
    h = app / "notes.md"
    h.write_text("# hi\n")
    assert auto.post_write_context(h) == ""


def test_post_write_silent_without_an_index(app):
    f = app / "src" / "components" / "MessageCard.tsx"
    f.write_text(BUBBLE)
    assert auto.post_write_context(f) == ""
