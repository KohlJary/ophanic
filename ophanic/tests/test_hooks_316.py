"""What bet #316's long build found wrong with plugin 1.5.0's hooks, each with its fix:
(a) the keyword gate, (b) the cap, (c) the catch, (d) the heads-up, (e) the draw nudge,
plus the one injection the library and the atlas share."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from ophanic.library import auto
from ophanic.library.core import load_library
from ophanic.library.dupes import CATCH_BAR
from ophanic.library.react import Project, scan_file

REPO = Path(__file__).resolve().parent.parent.parent
PLUGIN = REPO / "plugin"
FX = Path(__file__).parent / "fixtures"


def load_gate():
    spec = importlib.util.spec_from_file_location("ophanic_gate", PLUGIN / "hooks" / "gate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gate = load_gate()
PROMPTS = json.loads((FX / "gate_prompts.json").read_text())["prompts"]


def hook(mode, payload, env=None):
    e = dict(os.environ)
    e.update(env or {})
    r = subprocess.run([sys.executable, str(PLUGIN / "hooks" / "nudge.py"), mode], input=json.dumps(payload),
                       capture_output=True, text=True, timeout=30, env=e)
    return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout.strip() else ""


# ---- (a) the gate: the ask, not a UI vocabulary ---------------------------------------

def test_gate_prompt_set_is_big_and_mixed():
    assert len(PROMPTS) >= 40
    assert {(p["code"], p["ui"]) for p in PROMPTS} == {(True, True), (True, False), (False, True), (False, False)}


def test_gate_hit_rate_and_false_positives():
    pos = [p for p in PROMPTS if p["code"]]
    neg = [p for p in PROMPTS if not p["code"]]
    hits = sum(gate.wants_code(p["prompt"]) for p in pos)
    fps = [p["prompt"] for p in neg if gate.wants_code(p["prompt"])]
    assert hits == len(pos)                       # 69 of 69
    assert len(fps) <= 2, fps                     # the two in "final": a rundown that says "don't fix them", a compare


def test_gate_fires_on_bare_tickets_without_labels():
    for t in ["BAB-415 · Insights: activity feed\n\nAdd an Activity tab: a feed of what happened on the server.",
              "BAB-419 · Insights: audit log\n\nAdmins want the history of admin actions in Insights as well.\n\n"
              "- Search across entries.\n- Empty result: say so.",
              "BAB-420 · Insights: export\n\nOwners want to pull their data out.\n\n- It opens a dialog: pick what "
              "to export"]:
        assert gate.wants_code(t)


@pytest.mark.parametrize("prompt", ["commit this and push", "what's running now?", "thanks, that looks good",
                                    "Explain how the ChatView picks a panel.", "squash the last three commits into one",
                                    "Walk me through the composer. Don't change anything.", "lol yes"])
def test_gate_stays_out_of_non_code_prompts(prompt):
    assert not gate.wants_code(prompt)


def test_hook_in_a_ui_project_injects_on_a_plain_ticket_and_not_on_a_question(app):
    ctx = hook("prompt", {"prompt": "Add a pinned tab to the channel, with a count.", "cwd": str(app), "session_id": "a"},
               {"XDG_CACHE_HOME": os.environ["XDG_CACHE_HOME"], "PATH": "/nonexistent"})
    assert auto.REUSE_LINE in ctx
    assert hook("prompt", {"prompt": "why is typecheck slow?", "cwd": str(app), "session_id": "a"},
                {"PATH": "/nonexistent"}) == ""


# ---- (e) draw-first only for new views and layout changes ------------------------------

def test_draw_nudge_on_the_prompt_set():
    want = [p for p in PROMPTS if p["draw"]]
    got = [p for p in want if gate.draws(p["prompt"])]
    fps = [p["prompt"] for p in PROMPTS if not p["draw"] and gate.draws(p["prompt"])]
    assert len(got) >= len(want) - 1 and not fps   # 11 of 12, no false ones


def test_draw_nudge_skips_adding_to_an_existing_view(app):
    env = {"PATH": "/nonexistent"}
    add = hook("prompt", {"prompt": "Add a Members tab to Insights with search and sort.", "cwd": str(app),
                          "session_id": "d"}, env)
    assert "draw-first" not in add
    new = hook("prompt", {"prompt": "Build a server discovery page: a grid of public servers.", "cwd": str(app),
                          "session_id": "d"}, env)
    assert new.startswith("This is a new view or a layout change")


def test_session_line_no_longer_sends_every_ui_task_to_draw_first():
    r = subprocess.run([sys.executable, str(PLUGIN / "hooks" / "nudge.py"), "session"], capture_output=True,
                       text=True, timeout=10, stdin=subprocess.DEVNULL)
    text = json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "whenever a task involves a UI" not in text
    assert "new view, page or panel, or a layout change" in text and "lay-it-out" in text


# ---- (d) heads-up: only pairs the prompt is about --------------------------------------

def test_heads_up_only_when_the_prompt_relates(app):
    assert "Heads up" not in auto.prompt_context(app, "h1", prompt="Add a settings toggle for dark mode")
    ctx = auto.prompt_context(app, "h2", prompt="Show the chat message bubble with a reply button")
    assert ctx.startswith("Heads up") and "◆MessageItem" in ctx


def test_heads_up_without_a_prompt_keeps_the_old_order(app):
    assert auto.prompt_context(app, "h3").startswith("Heads up")


# ---- (b) the cap: ranking brings what the feature needs ---------------------------------

def test_ranked_index_brings_the_parts_a_list_detail_ticket_needs():
    from ophanic.library.rank import ranked_index
    lib = load_library(FX / "catch" / "babelr-library.json")
    text, chosen = ranked_index(lib.reusable, "BAB-419 Insights: audit log. Admins want the history of admin actions. "
                                              "Search across entries, filter, page through older entries.", 4000)
    names = {c.name for c in chosen}
    assert {"AuditLogPanel", "ListDetailView", "ScrollListView", "SidePanel"} <= names
    assert not any(c.export == "local" for c in chosen)   # locals can't be imported; they stay out


def test_library_and_atlas_share_one_injection(app):
    """The library takes the room the short lines and the atlas leave: about 4k in all."""
    ctx = auto.prompt_context(app, "c1", prompt="Add a pinned tab", cap=1500)
    assert len(ctx) <= 1500 + 200


# ---- (c) the catch: locals indexed, its own score, fresh pairs --------------------------

def _catch_rows(sub=""):
    lib = load_library(FX / "catch" / "babelr-library.json")
    exp = json.loads((FX / "catch" / sub / "expected.json").read_text())
    right = wrong = 0
    for kind in ("pos", "neg"):
        for f in sorted((FX / "catch" / sub / kind).glob("*.tsx")):
            rel = f"src/features/insights/{f.name}"
            comps = scan_file(Project([], global_types=False), f, rel)
            want = exp["pos"].get(f.name) if kind == "pos" else None
            for c, s, o, why in auto.catch_matches(lib, comps, rel):
                n, p = want.split("@") if want else ("", "")
                if want and o.name == n and (p == "*" or o.path.endswith("/" + p)):
                    right += 1
                else:
                    wrong += 1
    return right, wrong, len(exp["pos"])


def test_catch_on_fresh_pairs():
    right, wrong, n = _catch_rows()
    assert (right, wrong, n) == (14, 0, 16)       # the tuning batch at CATCH_BAR
    right, wrong, n = _catch_rows("held")
    assert (right, wrong, n) == (6, 6 - n, 6)     # the held batch (5/6 with 1 wrong before the parent rule)
    assert CATCH_BAR == 0.35


def test_catch_sees_a_local_helper_copied_into_a_new_file():
    lib = load_library(FX / "catch" / "babelr-library.json")
    f = FX / "catch" / "pos" / "ProfileSummary.tsx"
    rel = "src/features/insights/ProfileSummary.tsx"
    hits = auto.catch_matches(lib, scan_file(Project([], global_types=False), f, rel), rel)
    assert [(c.name, c.export, o.name, o.export) for c, s, o, w in hits] == [("UserAvatar", "local", "AvatarDisplay", "local")]


def test_catch_prefers_the_child_a_parent_forwards_props_to():
    lib = load_library(FX / "catch" / "babelr-library.json")
    f = FX / "catch" / "held" / "pos" / "CallButtons.tsx"
    rel = "src/features/insights/CallButtons.tsx"
    (c, s, o, why), = auto.catch_matches(lib, scan_file(Project([], global_types=False), f, rel), rel)
    assert o.name == "VoiceControls"              # not CallView, which renders it


def test_post_write_names_a_local_match_and_how_to_reuse_it(app):
    (app / "src" / "components" / "Stats.tsx").write_text(
        "function StatBox({ label, value, delta }: { label: string; value: number; delta: number }) {\n"
        "  return <div><span>{label}</span><strong>{value}</strong><em>{delta}</em></div>;\n}\n"
        "export function Stats() { return <section><StatBox label='a' value={1} delta={0} /></section>; }\n")
    auto.ensure(app)
    f = app / "src" / "pages" / "Overview.tsx"
    f.write_text("function Tile({ label, value, delta }: { label: string; value: number; delta: number }) {\n"
                 "  return <div><span>{label}</span><strong>{value}</strong><em>{delta}</em></div>;\n}\n"
                 "export function Overview() { return <main><Tile label='b' value={2} delta={1} /></main>; }\n")
    ctx = auto.post_write_context(f)
    assert "You just created ◆Tile; ◆StatBox (src/components/Stats.tsx) (defined in that file, not exported)" in ctx
    assert "export it from there" in ctx
