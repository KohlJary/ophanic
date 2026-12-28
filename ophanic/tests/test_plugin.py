"""The Claude Code plugin: two front doors to one implementation.

Every CLI subcommand has a slash command; the plugin works with no pip install
(a marketplace install copies plugin/ alone) through its vendored copy; the
resolver picks PATH, then vendored, then uvx/pipx; and when there's no Ophanic
at all the hooks stay silent and the commands say one line."""
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from ophanic.cli import build_parser

REPO = Path(__file__).resolve().parents[2]
PLUGIN = REPO / "plugin"

# CLI subcommands with no slash command, and why
NOT_SLASH_COMMANDS = {
    "parse": "machine output (JSON IR) for tools; in the plugin, /ophanic:check and /ophanic:draw validate drawings",
    "analyze": "an alias of reverse, which is /ophanic:diagram",
    "hook": "the plugin's own hooks call it",
}
# CLI capability -> plugin command file, where the names differ
RENAMED = {"reverse": "diagram"}
# capabilities that are CLI flags rather than subcommands
FLAG_COMMANDS = {"keep-in-repo": "library --keep-in-repo", "dupes": "library --dupes"}


def subcommands():
    parser = build_parser()
    action = next(a for a in parser._actions if a.__class__.__name__ == "_SubParsersAction")
    return set(action.choices)


def test_every_cli_capability_has_a_slash_command():
    commands = {p.stem for p in (PLUGIN / "commands").glob("*.md")}
    missing = []
    for sub in sorted(subcommands()):
        if sub in NOT_SLASH_COMMANDS:
            continue
        if RENAMED.get(sub, sub) not in commands:
            missing.append(sub)
    for cmd in FLAG_COMMANDS:
        if cmd not in commands:
            missing.append(cmd)
    assert not missing, f"CLI capabilities without a plugin command: {missing}"
    for name in commands:
        text = (PLUGIN / "commands" / f"{name}.md").read_text()
        assert '"${CLAUDE_PLUGIN_ROOT}/bin/ophanic"' in text, f"{name}.md doesn't run through the resolver"


def test_skills_run_tools_through_the_resolver():
    for skill in ("draw-first", "lay-it-out"):
        text = (PLUGIN / "skills" / skill / "SKILL.md").read_text()
        assert '${CLAUDE_PLUGIN_ROOT}/bin/ophanic' in text
    assert "Reuse first" in (PLUGIN / "skills" / "draw-first" / "SKILL.md").read_text()


def test_versions():
    import re
    assert json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())["version"] == "1.6.0"
    version = re.search(r'^version = "([^"]+)"', (REPO / "pyproject.toml").read_text(), re.M).group(1)
    assert version == "1.3.0"
    import ophanic
    assert ophanic.__version__ == version


def test_hooks_json_registers_the_post_write_catch():
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())["hooks"]
    post = hooks["PostToolUse"][0]
    assert post["matcher"] == "Write|Edit|MultiEdit" and "nudge.py\" post" in post["hooks"][0]["command"]


def test_vendored_copy_matches_the_package():
    spec = importlib.util.spec_from_file_location("vendor_plugin", REPO / "scripts" / "vendor_plugin.py")
    vendor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vendor)
    files = vendor.vendored_files()
    assert files, "nothing to vendor?"
    stale = [str(f) for f in files if not (vendor.DEST / f).is_file()
             or (vendor.DEST / f).read_bytes() != (vendor.SRC / f).read_bytes()]
    extra = [str(p.relative_to(vendor.DEST)) for p in vendor.DEST.rglob("*.py")
             if "__pycache__" not in p.parts and p.relative_to(vendor.DEST) not in files]
    assert not stale and not extra, f"run `python scripts/vendor_plugin.py` (stale: {stale}, extra: {extra})"


# ---- the resolver ------------------------------------------------------------------

def load_resolve(plugin_root: Path):
    spec = importlib.util.spec_from_file_location(f"resolve_{id(plugin_root)}", plugin_root / "bin" / "resolve.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses look their module up
    spec.loader.exec_module(mod)
    return mod


def fake_exe(d: Path, name: str, version_line: str) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    p.write_text(f"#!/bin/sh\necho '{version_line}'\n")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return p


def test_resolver_order(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    res = load_resolve(PLUGIN)
    bin_new = tmp_path / "new"
    fake_exe(bin_new, "ophanic", "ophanic 1.3.0")
    monkeypatch.setenv("PATH", str(bin_new))
    assert res.resolve(fast=True).kind == "path"             # 1. PATH, new enough
    bin_old = tmp_path / "old"
    fake_exe(bin_old, "ophanic", "usage: ophanic {parse,generate}")   # 1.1.0 has no --version
    monkeypatch.setenv("PATH", str(bin_old))
    assert res.resolve(fast=True).kind == "vendored"         # 2. the plugin's own copy
    monkeypatch.setattr(res, "LIB", tmp_path / "no-lib")
    tools = tmp_path / "tools"
    fake_exe(tools, "uvx", "ophanic 1.3.0")
    fake_exe(tools, "pipx", "ophanic 1.3.0")
    monkeypatch.setenv("PATH", str(tools))
    assert res.resolve(fast=True) is None                    # hooks never wait on uvx/pipx
    assert res.resolve().kind == "uvx"                       # 3. uvx
    (tools / "uvx").unlink()
    assert res.resolve().kind == "pipx"                      # 4. pipx
    monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
    assert res.resolve() is None


# ---- a marketplace install: plugin/ alone, the package not importable --------------

def isolated_plugin(tmp_path: Path, vendored: bool) -> Path:
    dest = tmp_path / "installed" / "ophanic"
    shutil.copytree(PLUGIN, dest, ignore=shutil.ignore_patterns("__pycache__"))
    if not vendored:
        shutil.rmtree(dest / "lib")
    return dest


def clean_env(tmp_path: Path) -> dict:
    bindir = tmp_path / "pybin"
    bindir.mkdir(exist_ok=True)
    py = bindir / "python3"
    if not py.exists():
        py.symlink_to(sys.executable)
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV")}
    env.update(PATH=str(bindir), XDG_CACHE_HOME=str(tmp_path / "cache"), HOME=str(tmp_path / "home"))
    return env


def run_hook(plugin: Path, mode: str, payload: dict, env: dict, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", str(plugin / "hooks" / "nudge.py"), mode],
                          input=json.dumps(payload), capture_output=True, text=True, env=env, cwd=cwd, timeout=30)


def test_plugin_alone_with_no_ophanic_stays_silent(app, tmp_path):
    plugin = isolated_plugin(tmp_path, vendored=False)
    env = clean_env(tmp_path)
    r = run_hook(plugin, "prompt", {"prompt": "fix the sidebar layout", "cwd": str(app), "session_id": "s"}, env, app)
    assert r.returncode == 0 and r.stderr == ""
    ctx = json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
    assert ctx.startswith("This is a new view or a layout change") and "◆" not in ctx and "Python" not in ctx
    r = run_hook(plugin, "post", {"tool_input": {"file_path": str(app / "src" / "components" / "X.tsx")}}, env, app)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == ""
    r = subprocess.run([sys.executable, "-I", str(plugin / "bin" / "ophanic"), "library"],
                       capture_output=True, text=True, env=env, cwd=app, timeout=30)
    assert r.returncode == 127
    assert r.stdout.strip() == "Ophanic's tools need Python: `pipx install ophanic`."


def test_plugin_alone_with_vendored_copy_works(app, tmp_path):
    plugin = isolated_plugin(tmp_path, vendored=True)
    env = clean_env(tmp_path)
    r = run_hook(plugin, "prompt", {"prompt": "fix the chat message bubble layout", "cwd": str(app),
                                    "session_id": "s"}, env, app)
    ctx = json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "Heads up" in ctx and "\n◆Button props: " in ctx
    assert not (app / "layouts").exists()
    f = app / "src" / "components" / "MessageCard.tsx"
    f.write_text((Path(__file__).parent / "test_library_auto.py").read_text().split('BUBBLE = """')[1].split('"""')[0])
    r = run_hook(plugin, "post", {"tool_name": "Write", "tool_input": {"file_path": str(f)}}, env, app)
    out = json.loads(r.stdout)["hookSpecificOutput"]
    assert out["hookEventName"] == "PostToolUse" and out["additionalContext"].startswith("You just created ◆MessageCard")
    r = subprocess.run([sys.executable, "-I", str(plugin / "bin" / "ophanic"), "check", "--help"],
                       capture_output=True, text=True, env=env, cwd=app, timeout=30)
    assert r.returncode == 0 and "--strict" in r.stdout
    r = subprocess.run([sys.executable, "-I", str(plugin / "bin" / "ophanic"), "library", "-q"],
                       capture_output=True, text=True, env=env, cwd=app, timeout=30)
    assert r.returncode == 0 and (app / "layouts" / "library.md").is_file()


def test_session_hook_unchanged(tmp_path):
    r = subprocess.run([sys.executable, str(PLUGIN / "hooks" / "nudge.py"), "session"],
                       capture_output=True, text=True, timeout=10)
    assert json.loads(r.stdout)["hookSpecificOutput"]["hookEventName"] == "SessionStart"


def test_vendored_see_runs_or_says_it_needs_a_browser(tmp_path):
    """see is stdlib-only (it drives a system Chromium itself), so the vendored copy runs it;
    with no browser on PATH it says so in one line instead of failing."""
    plugin = isolated_plugin(tmp_path, vendored=True)
    env = clean_env(tmp_path)
    page = tmp_path / "p.html"
    page.write_text('<header data-c="Top">hi</header>')
    r = subprocess.run([sys.executable, "-I", str(plugin / "bin" / "ophanic"), "see", "--help"],
                       capture_output=True, text=True, env=env, cwd=tmp_path, timeout=30)
    assert r.returncode == 0 and "--against" in r.stdout
    r = subprocess.run([sys.executable, "-I", str(plugin / "bin" / "ophanic"), "see", str(page)],
                       capture_output=True, text=True, env=env, cwd=tmp_path, timeout=60)
    if r.returncode == 3:   # no browser on this PATH (the usual case here: PATH is python3 alone)
        assert r.stdout.strip().startswith("ophanic see needs a headless browser")
    else:                   # Playwright was importable after all
        assert r.returncode == 0 and "A Top" in r.stdout
