"""ophanic see: the tile map, legend, notices and the drawing diff on synthetic boxes
(no browser), plus one real render that skips when there's no browser."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from ophanic.cli import main
from ophanic.see import browser, see
from ophanic.see.diff import block_target, compare, diff_all, render_diff, widths_for
from ophanic.see.drawing import load_drawing, match_name
from ophanic.see.grid import (Box, capture_from_raw, legend, notices, project, relation,
                              render_text)


def el(name, l, t, r, b, parent=-1, vis=True, **kw):
    return dict(name=name, l=l, t=t, r=r, b=b, vis=vis, parent=parent, leaf=kw.pop("leaf", True), **kw)


def raw(els, vw=640, vh=400, sw=None, sh=None, **kw):
    return dict(vw=vw, vh=vh, sw=sw or vw, sh=sh or vh, mode="data-c", els=els, **kw)


# A 640x400 page: a header across the top, a sidebar and a main column under it,
# a button inside main, and a hidden drawer.
PAGE = [
    el("Header", 0, 0, 640, 50, leaf=False),
    el("Sidebar", 0, 50, 160, 400),
    el("Main", 160, 50, 640, 400, leaf=False),
    el("Button", 180, 70, 260, 90, parent=2, text="Save"),
    el("Drawer", 0, 0, 0, 0, vis=False),
]


def cap(els=PAGE, state="initial", width=640, **kw):
    return capture_from_raw(raw(els, **kw), state, width)


# ---- the grid ----------------------------------------------------------------------

def test_projection_smallest_box_wins_and_floor_is_dots():
    c = cap()
    tm = project(c, cols=32, max_rows=40)
    assert tm.px_col == 20 and tm.px_row == 40          # cells twice as tall as wide
    assert len(tm.rows) == 10 and all(len(r) == 32 for r in tm.rows)
    assert tm.rows[0] == "A" * 32                        # Header
    assert tm.rows[1].startswith("BBBBBBBB" + "CC")      # Sidebar, then Main
    assert tm.rows[2][11] == "D"                         # Button, under a cell: still one cell, at its centre
    big = PAGE[:3] + [el("Button", 180, 60, 260, 120, parent=2)]
    row = project(cap(big), cols=32).rows[2]
    assert row[8:13] == "CDDDD"                          # smaller than Main, so it wins its cells
    assert "E" not in "".join(tm.rows)                   # hidden: no glyph on the map
    c2 = cap([el("Box", 0, 0, 100, 100)])
    assert project(c2, cols=32).rows[1].startswith("AAAAA.")


def test_tiny_leaf_still_gets_a_cell_and_tall_pages_cap_rows():
    c = cap([el("Page", 0, 0, 640, 4000, leaf=False), el("Dot", 300, 1990, 304, 1994, parent=0)], sh=4000)
    tm = project(c, cols=32, max_rows=20)
    assert len(tm.rows) == 20 and tm.px_row == 200
    assert "B" in "".join(tm.rows)


def test_thin_bar_shows_as_a_strip_under_its_children():
    els = [el("Page", 0, 0, 640, 400, leaf=False), el("Bar", 40, 44, 600, 76, parent=0, leaf=False),
           el("Btn", 500, 48, 560, 72, parent=1)]
    row = project(cap(els), cols=32).rows[1]
    assert row == "AA" + "B" * 23 + "CCC" + "BB" + "AA"


def test_sideways_overflow_gets_extra_columns_and_a_notice():
    c = cap([el("Wide", 0, 0, 960, 100)], sw=960)
    tm = project(c, cols=32)
    assert tm.cols == 32 and tm.total_cols == 48
    text = render_text(c, tm)
    assert "the viewport ends after col 31" in text and "|" in text
    assert any("scrolls sideways: 960px" in n and "Wide reaches 960px" in n for n in notices(c))


def test_legend_sizes_nesting_hidden_and_counts():
    els = PAGE + [el("Button", 300, 70, 380, 90, parent=2, text="Save")]
    c = cap(els)
    tm = project(c, cols=32)
    leg = {i["name"]: i for i in legend(c, tm)}
    assert leg["Header"]["w_pct"] == 100 and leg["Header"]["h_pct"] == 12
    assert leg["Main"]["x_pct"] == 25 and leg["Main"]["y_px"] == 50
    assert leg["Button"]["count"] == 2 and leg["Button"]["depth"] == 1 and leg["Button"]["text"] == "Save"
    assert leg["Drawer"]["visible"] is False
    text = render_text(c, tm, title="page.html")
    assert "  D   Button" in text and "×2" in text
    assert "hidden: Drawer" in text
    assert text.splitlines()[0].startswith("page.html  [initial @ 640px]")


def test_display_contents_is_explained_not_just_hidden():
    els = [el("Box", 0, 0, 0, 0, vis=False, contents=True, leaf=False), el("Child", 0, 0, 100, 50, parent=0)]
    c = cap(els)
    assert "Box (display: contents: no box of its own" in render_text(c, project(c))


def test_notices_overlap_stray_text_empty_state_overflow():
    els = [el("A", 0, 0, 300, 100), el("B", 250, 50, 500, 150, pos="fixed"), el("C", 0, 200, 100, 300)]
    c = cap(els, untagged=[dict(text="No conversations", l=0, t=320, r=200, b=340)],
            empty=[dict(el=-1, text="No conversations", items=3)],
            overflow=[dict(el=2, text="averyveryverylongword", by=37)])
    ns = notices(c)
    assert "A and B overlap by 50×50px (B is fixed)" in ns
    assert any(n.startswith("text outside every component ('?' on the map): \"No conversations\"") for n in ns)
    assert "empty-state text \"No conversations\" is showing next to 3 real items" in ns
    assert "text overflows its box by 37px in C: \"averyveryverylongword\"" in ns
    assert "?" in "".join(project(c, cols=32).rows)
    # nested boxes are not overlaps
    assert not any("overlap" in n for n in notices(cap()))


def test_relation():
    a, b = Box(0, 0, 100, 100), Box(100, 0, 200, 100)
    assert relation(a, b) == "left of" and relation(b, a) == "right of"
    assert relation(Box(0, 0, 100, 50), Box(0, 60, 100, 90)) == "above"
    assert relation(Box(0, 0, 100, 100), Box(50, 50, 150, 150)) is None


# ---- the drawing -------------------------------------------------------------------

DRAWING = """# Page

@desktop
┌────────────────────────────────────────┐
│ ┌────────────────────────────────────┐ │
│ │ ◆Header                            │ │
│ └────────────────────────────────────┘ │
│ ┌────────┐ ┌─────────────────────────┐ │
│ │ ◆Sideb │ │ ◆Main                   │ │
│ │ ar     │ │ ┌──────────┐            │ │
│ │        │ │ │ ◆Button  │            │ │
│ │        │ │ └──────────┘            │ │
│ └────────┘ └─────────────────────────┘ │
└────────────────────────────────────────┘

@narrow
┌──────────────────────┐
│ ┌──────────────────┐ │
│ │ ◆Header          │ │
│ └──────────────────┘ │
│ ┌──────────────────┐ │
│ │ ◆Main            │ │
│ └──────────────────┘ │
└──────────────────────┘
"""


@pytest.fixture
def drawing(tmp_path):
    p = tmp_path / "page.oph"
    p.write_text(DRAWING)
    return p


def test_drawing_reads_wrapped_names_and_boxes(drawing):
    lays = load_drawing(drawing)
    assert [l.name for l in lays] == ["desktop", "narrow"]
    desk = {c.name: c for c in lays[0].comps}
    assert set(desk) == {"Header", "Sideb", "Main", "Button"}
    assert desk["Sideb"].key == "Sidebar" and desk["Sideb"].wrapped
    assert match_name(desk["Sideb"], ["Header", "Sidebar", "Main"]) == "Sidebar"
    assert desk["Button"].parent.name == "Main"
    assert desk["Main"].box.w > 0.6 and desk["Sideb"].box.w < 0.3
    assert len(lays[0].rows) == 1 and [c.name for c in lays[0].rows[0].comps] == ["Sideb", "Main"]


def test_diff_matches_when_the_build_follows_the_drawing(drawing):
    lays = load_drawing(drawing)
    d = compare(lays[0], cap(PAGE[:4]), lays)
    assert d.items == []


def test_diff_lists_differences_in_plain_words(drawing):
    lays = load_drawing(drawing)
    # sidebar moved to the right, button pulled out of main, an extra Footer, Header missing
    els = [
        el("Main", 0, 0, 480, 400, leaf=False),
        el("Sidebar", 480, 0, 640, 400),
        el("Button", 500, 20, 580, 40, parent=1),
        el("Footer", 0, 380, 640, 400),
    ]
    d = compare(lays[0], cap(els), lays)
    kinds = [i["kind"] for i in d.items]
    text = "\n".join(i["text"] for i in d.items)
    assert "◆Header is drawn, but nothing in the build is tagged with that name" in text
    assert "Footer is in the build but not in the drawing" in text
    assert "◆Button should be inside ◆Main, but the build puts it outside" in text
    assert "◆Button is inside ◆Sidebar in the build; the drawing has it outside" in text
    assert "◆Sidebar should be left of ◆Main; the build has it right of ◆Main" in text
    assert {"missing", "extra", "containment", "order"} <= set(kinds)


def test_diff_widths_and_breakpoint_visibility(drawing):
    lays = load_drawing(drawing)
    els = [el("Header", 0, 0, 640, 50), el("Sidebar", 0, 50, 400, 400), el("Main", 400, 50, 640, 400, leaf=False),
           el("Button", 420, 70, 500, 90, parent=2)]
    d = compare(lays[0], cap(els), lays, tol=0.10)
    text = "\n".join(i["text"] for i in d.items)
    assert "◆Sidebar takes 62% of its row in the build; drawn 27%" in text
    # at phone width the narrow block leaves Sidebar and Button out
    phone = [el("Header", 0, 0, 390, 50), el("Main", 0, 50, 200, 800, leaf=False),
             el("Sidebar", 0, 800, 390, 900), el("Button", 10, 70, 90, 90, parent=1)]
    d = compare(lays[1], cap(phone, width=390, vw=390, vh=844), lays)
    text = "\n".join(i["text"] for i in d.items)
    assert "Sidebar is visible at 390px, but @narrow leaves it out: hide it here" in text
    assert "◆Main is 51% of the page wide in the build; drawn 83%" in text
    hidden = [el("Header", 0, 0, 390, 50), el("Main", 0, 0, 0, 0, vis=False)]
    d = compare(lays[1], cap(hidden, width=390, vw=390), lays)
    assert any(i["text"] == "◆Main is drawn in @narrow but hidden at 390px" for i in d.items)


def test_block_targets_and_widths():
    assert block_target("desktop", [], [1280, 390], False) == ("initial", 1280)
    assert block_target("narrow", [], [1280, 390], False) == ("initial", 390)
    assert block_target("mobile", [], [1280, 390], False) == ("initial", 390)
    assert block_target("empty", ["empty"], [1280, 390], False) == ("empty", 1280)
    assert block_target("390", [], [1280, 390], False) == ("initial", 390)
    assert "not a width or a --state" in block_target("hover", [], [1280, 390], False)
    assert "no desktop width" in block_target("desktop", [], [390], False)
    assert block_target("whatever", [], [1280, 390], True) == ("initial", 1280)


def test_widths_for_adds_what_the_drawing_names(tmp_path):
    p = tmp_path / "t.oph"
    p.write_text(DRAWING.replace("@narrow", "@tablet"))
    assert widths_for(load_drawing(p), [1280, 390]) == [390, 768, 1280]


def test_diff_all_and_render(drawing):
    lays = load_drawing(drawing)
    def x2(e):
        return dict(e, l=e["l"] * 2, t=e["t"] * 2, r=e["r"] * 2, b=e["b"] * 2)
    caps = {("initial", 1280): cap([x2(e) for e in PAGE[:4]], width=1280, vw=1280, vh=800)}
    text = render_diff(diff_all(lays, caps, [], [1280, 390]), "page.oph")
    assert "@desktop vs initial @ 1280px: matches the drawing" in text
    assert "@narrow: skipped (@narrow: no capture for initial at 390px)" in text
    text = render_diff(diff_all(lays, caps, [], [640]), "page.oph")
    assert "@desktop: skipped (@desktop: no desktop width (900px or more) rendered)" in text


# ---- the CLI -----------------------------------------------------------------------

def test_cli_without_a_browser_says_one_line(tmp_path, monkeypatch, capsys):
    page = tmp_path / "p.html"
    page.write_text("<p>hi</p>")
    monkeypatch.setattr(browser, "available", lambda backend="auto": None)
    assert main(["see", str(page)]) == 3
    assert capsys.readouterr().out.strip() == browser.NEED_BROWSER


def test_cli_rejects_bad_state_and_widths(tmp_path, capsys):
    page = tmp_path / "p.html"
    page.write_text("<p>hi</p>")
    assert main(["see", str(page), "--state", "nojs"]) == 2
    assert main(["see", str(page), "--widths", "abc"]) == 2
    assert main(["see", str(page), "--against", str(tmp_path / "missing.oph")]) == 2


def _fake_browser(tmp_path, stderr):
    exe = tmp_path / "chromium"
    exe.write_text(f"#!/bin/sh\necho '{stderr}' >&2\nexit 1\n")
    exe.chmod(0o755)
    return str(exe)


@pytest.mark.skipif(os.name == "nt", reason="needs a shell script")
@pytest.mark.parametrize("stderr, says", [
    ("FATAL:zygote_host_impl_linux.cc] No usable sandbox!", "OPHANIC_NO_SANDBOX=1"),
    ("FATAL:something else broke", "something else broke"),
])
def test_installed_browser_that_wont_start_says_why(tmp_path, monkeypatch, stderr, says):
    monkeypatch.setenv("OPHANIC_CHROMIUM", _fake_browser(tmp_path, stderr))
    page = tmp_path / "p.html"
    page.write_text("<p>hi</p>")
    with pytest.raises(browser.BrowserMissing) as e:
        browser.capture_all(str(page), [390], [], backend="cdp")
    assert says in str(e.value)
    assert "install Chromium" not in str(e.value)


# ---- one real render ---------------------------------------------------------------

HTML = """<!doctype html><html><head><style>
body{margin:0;font:16px sans-serif}
header{height:50px} .row{display:flex;height:350px}
aside{width:25%} main{flex:1}
@media (max-width:600px){aside{display:none}}
</style></head><body>
<header data-c="Header">Title</header>
<div class="row"><aside data-c="Sidebar">Nav</aside>
<main data-c="Main"><button data-c="Button">Save</button><p class="empty">No items</p>
<ul><li>One</li><li>Two</li></ul></main></div>
<div id="menu" data-c="Menu" hidden>Menu</div>
</body></html>"""


@pytest.mark.skipif(browser.available() is None, reason="no headless browser here")
def test_real_render_and_diff(tmp_path, drawing):
    page = tmp_path / "page.html"
    page.write_text(HTML)
    res = see(str(page), widths=[1280, 390], against=str(drawing),
              states=[("menu", "document.getElementById('menu').hidden = false")])
    assert [(c.state, c.width) for c in res.captures] == [("initial", 1280), ("initial", 390),
                                                          ("menu", 1280), ("menu", 390)]
    desk, phone = res.captures[0], res.captures[1]
    assert desk.components["Header"].box.w == 1280
    assert round(desk.components["Sidebar"].box.w) == 320
    assert not phone.components["Sidebar"].visible
    assert not desk.components["Menu"].visible and res.captures[2].components["Menu"].visible
    text = res.text()
    assert "hidden: Menu" in text
    assert "empty-state text \"No items\" is showing in Main next to 2 real items" in text
    diff = {d.block: d for d in res.diffs}
    assert diff["desktop"].width == 1280 and diff["narrow"].width == 390
    assert not [i for i in diff["desktop"].items if i["kind"] not in ("notice", "extra")]
    data = json.loads(json.dumps(res.to_dict()))
    assert data["backend"] in ("playwright", "cdp") and len(data["captures"]) == 4
    assert data["captures"][0]["map"][0].startswith("AAAA")
