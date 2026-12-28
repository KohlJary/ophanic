"""Tests for design tokens, phase 1: `prop:$token` in boxes (doc/ophanic-tokens-SPEC.md)."""

from pathlib import Path

import pytest

from ophanic import parse, parse_file
from ophanic.adapters.figma import FigmaConverter, FigmaOptions
from ophanic.adapters.react import (
    ReactOptions,
    generate_react,
    generate_tailwind_preset,
    generate_tokens_css,
)
from ophanic.cli import main
from ophanic.errors import OphanicError, TokenError
from ophanic.models import NodeType

REPO = Path(__file__).resolve().parents[2]

TOKENS = """@tokens
# Colors
surface: #1e1e2e
text: #e6e6e6
# Typography
heading: Inter / 20px / 600 / 1.3
body: Inter / 15px / 400 / 1.5
# Spacing
space-2: 8px
space-3: 12px
# Radius
r-2: 6px
# Shadow
lift: 0 1px 3px #0003
"""

CARD = """@desktop
┌──────────────────────────────────────────────────┐
│ ◆Card  pad:$space-3  tone:$surface  radius:$r-2  │
│ ┌──────────────────────────────────────────────┐ │
│ │ title  type:$heading  ink:$text              │ │
│ └──────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────┘
"""

CARD_DOC = "# Card\n\n" + TOKENS + "\n" + CARD


def one_box(label_line: str, tokens: str = TOKENS) -> str:
    """A document with one box whose first line is `label_line`."""
    width = max(len(label_line) + 2, 20)
    return (
        tokens
        + "\n@desktop\n"
        + "┌" + "─" * width + "┐\n"
        + "│ " + label_line.ljust(width - 1) + "│\n"
        + "└" + "─" * width + "┘\n"
    )


def line_of(text: str, needle: str) -> int:
    """0-indexed line of the first line containing needle."""
    return next(i for i, ln in enumerate(text.split("\n")) if needle in ln)


class TestParsingProps:
    def test_card_example(self):
        """The spec's box: ◆Card's style on the container, pairs out of title's name."""
        doc = parse(CARD_DOC)
        root = doc.breakpoints[0].root
        assert root.type == NodeType.CONTAINER
        assert root.name == "Card"
        assert root.style == {"pad": "space-3", "tone": "surface", "radius": "r-2"}
        title = root.children[0]
        assert title.type == NodeType.LABEL
        assert title.name == "title"
        assert title.style == {"type": "heading", "ink": "text"}

    def test_all_props(self):
        doc = parse(one_box(
            "box pad:$space-2 gap:$space-3 tone:$surface ink:$text "
            "type:$body radius:$r-2 border:$text shadow:$lift"
        ))
        node = doc.breakpoints[0].root
        assert node.name == "box"
        assert node.style == {
            "pad": "space-2", "gap": "space-3", "tone": "surface", "ink": "text",
            "type": "body", "radius": "r-2", "border": "text", "shadow": "lift",
        }

    def test_label_without_pairs_unchanged(self):
        doc = parse(one_box("Hello  world"))
        node = doc.breakpoints[0].root
        assert node.name == "Hello  world"
        assert node.style == {}

    def test_ordinary_colons_stay_text(self):
        """Words like Status:Active or 12:30 aren't pairs (no known prop, no $)."""
        doc = parse(one_box("Status:Active at 12:30"))
        node = doc.breakpoints[0].root
        assert node.name == "Status:Active at 12:30"
        assert node.style == {}

    def test_pairs_only_from_first_text_line(self):
        text = TOKENS + """
@desktop
┌────────────────────────────┐
│ Card pad:$space-2          │
│ more pad:$space-3          │
└────────────────────────────┘
"""
        node = parse(text).breakpoints[0].root
        assert node.style == {"pad": "space-2"}

    def test_container_without_own_text(self):
        """A container with no text of its own still has no name or style."""
        text = TOKENS + """
@desktop
┌──────────────────────────────┐
│ ┌──────────────────────────┐ │
│ │ inner pad:$space-2       │ │
│ └──────────────────────────┘ │
└──────────────────────────────┘
"""
        root = parse(text).breakpoints[0].root
        assert root.name is None
        assert root.style == {}
        assert root.children[0].style == {"pad": "space-2"}

    def test_component_state_styles(self):
        text = TOKENS + """
## ◆Button
@default
┌──────────────────────────┐
│ Go tone:$surface         │
└──────────────────────────┘
"""
        doc = parse(text)
        assert doc.components[0].states["default"].style == {"tone": "surface"}


class TestTokensSection:
    def test_new_subsections(self):
        tokens = parse(CARD_DOC).tokens
        assert [(t.name, t.value) for t in tokens.spacing] == [
            ("space-2", "8px"), ("space-3", "12px"),
        ]
        assert [(t.name, t.value) for t in tokens.radius] == [("r-2", "6px")]
        assert [(t.name, t.value) for t in tokens.shadow] == [
            ("lift", "0 1px 3px #0003"),
        ]
        assert [c.name for c in tokens.colors] == ["surface", "text"]
        assert tokens.typography[0].line_height == "1.3"

    def test_kind_from_subsection_not_value(self):
        """Under # Spacing a value is spacing even if it would guess as a color."""
        tokens = parse("@tokens\n# Spacing\nwide: 100px\n").tokens
        assert [t.name for t in tokens.spacing] == ["wide"]
        assert tokens.colors == []

    def test_guessing_without_headers(self):
        tokens = parse("@tokens\nred: #ff0000\nbody: Inter / 16px / 400\n").tokens
        assert [c.name for c in tokens.colors] == ["red"]
        assert [t.name for t in tokens.typography] == ["body"]

    def test_oph_section_round_trip(self):
        tokens = parse(CARD_DOC).tokens
        again = parse(tokens.to_oph_section()).tokens
        assert again.to_dict() == tokens.to_dict()


class TestErrors:
    def test_literal_value(self):
        text = one_box("box pad:12px")
        with pytest.raises(TokenError) as e:
            parse(text)
        msg = str(e.value)
        assert "pad:12px" in msg and "literal" in msg and "@tokens" in msg
        assert e.value.line == line_of(text, "pad:12px")

    def test_unknown_prop(self):
        text = one_box("box margin:$space-2")
        with pytest.raises(TokenError) as e:
            parse(text)
        msg = str(e.value)
        assert "margin" in msg
        assert "pad, gap, tone, ink, type, radius, border, shadow" in msg
        assert e.value.line == line_of(text, "margin:")

    def test_undefined_token(self):
        text = one_box("box pad:$space-9")
        with pytest.raises(TokenError) as e:
            parse(text)
        assert "$space-9" in str(e.value)
        assert e.value.line == line_of(text, "space-9")
        assert f"at line {e.value.line + 1}" in str(e.value)

    def test_undefined_token_without_tokens_section(self):
        with pytest.raises(TokenError, match=r"\$surface"):
            parse(one_box("box tone:$surface", tokens=""))

    def test_repeated_name(self):
        text = "@tokens\n# Colors\nwhite: #ffffff\nblack: #000000\nwhite: #f5f5f5\n"
        with pytest.raises(TokenError) as e:
            parse(text)
        msg = str(e.value)
        assert "'white'" in msg and "twice" in msg and "white-2" in msg
        assert e.value.line == 4

    def test_repeated_name_across_kinds(self):
        with pytest.raises(TokenError, match="'lift'"):
            parse("@tokens\n# Spacing\nlift: 4px\n# Shadow\nlift: 0 1px 2px #000\n")

    def test_wrong_kind(self):
        with pytest.raises(TokenError, match="pad takes a spacing token.*'surface' is a color"):
            parse(one_box("box pad:$surface"))

    def test_type_takes_whole_token(self):
        with pytest.raises(TokenError, match="whole typography token"):
            parse(one_box("box type:$body/600"))

    def test_prop_twice(self):
        with pytest.raises(TokenError, match="'pad' is set twice"):
            parse(one_box("box pad:$space-2 pad:$space-3"))

    def test_token_error_is_ophanic_error(self):
        assert issubclass(TokenError, OphanicError)


class TestIR:
    def test_style_in_to_dict(self):
        d = parse(CARD_DOC).to_dict()
        layout = d["breakpoints"][0]["layout"]
        assert layout["style"] == {"pad": "space-3", "tone": "surface", "radius": "r-2"}
        assert layout["children"][0]["style"] == {"type": "heading", "ink": "text"}
        assert layout["children"][0]["name"] == "title"

    def test_no_style_key_when_unstyled(self):
        d = parse(one_box("plain")).to_dict()
        assert "style" not in d["breakpoints"][0]["layout"]

    def test_ir_carries_names_not_values(self):
        js = parse(CARD_DOC).to_dict()["breakpoints"][0]["layout"]
        assert "12px" not in str(js) and "#1e1e2e" not in str(js)


class TestCssVars:
    def test_tokens_css(self):
        css = generate_tokens_css(parse(CARD_DOC))
        assert css.startswith(":root {")
        for line in [
            "--space-3: 12px;",
            "--color-surface: #1e1e2e;",
            "--radius-r-2: 6px;",
            "--shadow-lift: 0 1px 3px #0003;",
            "--type-body-family: Inter;",
            "--type-body-size: 15px;",
            "--type-body-weight: 400;",
            "--type-body-line-height: 1.5;",
        ]:
            assert line in css

    def test_spacing_var_prefix(self):
        css = parse("@tokens\n# Spacing\nsm: 4px\n").tokens.to_css_vars()
        assert "--space-sm: 4px;" in css

    def test_react_style_attrs(self):
        jsx = generate_react(parse(CARD_DOC))
        assert "import './tokens.css';" in jsx
        assert (
            "style={{ padding: 'var(--space-3)', background: 'var(--color-surface)', "
            "borderRadius: 'var(--radius-r-2)' }}"
        ) in jsx
        assert "fontFamily: 'var(--type-heading-family)'" in jsx
        assert "lineHeight: 'var(--type-heading-line-height)'" in jsx
        assert "color: 'var(--color-text)'" in jsx
        assert ">title</div>" in jsx

    def test_border_and_shadow(self):
        jsx = generate_react(parse(one_box("box border:$text shadow:$lift")))
        assert "border: '1px solid var(--color-text)'" in jsx
        assert "boxShadow: 'var(--shadow-lift)'" in jsx

    def test_no_tokens_no_import(self):
        jsx = generate_react(parse(one_box("plain", tokens="")))
        assert "tokens.css" not in jsx
        assert "style=" not in jsx


class TestTailwind:
    def test_classes(self):
        jsx = generate_react(parse(CARD_DOC), ReactOptions(token_mode="tailwind"))
        assert "p-space-3" in jsx and "bg-surface" in jsx and "rounded-r-2" in jsx
        assert "font-heading text-heading text-text" in jsx
        assert "style=" not in jsx
        assert "tokens.css" not in jsx

    def test_pad_replaces_default_label_padding(self):
        jsx = generate_react(
            parse(one_box("box pad:$space-2")), ReactOptions(token_mode="tailwind")
        )
        assert 'className="p-space-2"' in jsx

    def test_theme_from_to_tailwind_config(self):
        doc = parse(CARD_DOC)
        cfg = doc.tokens.to_tailwind_config()
        assert cfg["spacing"] == {"space-2": "8px", "space-3": "12px"}
        assert cfg["colors"]["surface"] == "#1e1e2e"
        assert cfg["borderRadius"] == {"r-2": "6px"}
        assert cfg["boxShadow"] == {"lift": "0 1px 3px #0003"}
        assert cfg["fontSize"]["heading"] == ["20px", {"lineHeight": "1.3", "fontWeight": "600"}]
        preset = generate_tailwind_preset(doc)
        assert "module.exports" in preset and '"space-3": "12px"' in preset


class TestRoundTrip:
    def test_cli_parse_then_generate(self, tmp_path, capsys):
        src = tmp_path / "card.oph"
        src.write_text(CARD_DOC, encoding="utf-8")

        assert main(["parse", str(src)]) == 0
        assert '"style": {"pad": "space-3"' in capsys.readouterr().out

        out = tmp_path / "Card.jsx"
        assert main(["generate", str(src), "-o", str(out)]) == 0
        assert "var(--space-3)" in out.read_text()
        assert "--space-3: 12px;" in (tmp_path / "tokens.css").read_text()

        out_tw = tmp_path / "tw" / "Card.jsx"
        out_tw.parent.mkdir()
        assert main(["generate", str(src), "--tailwind", "-o", str(out_tw)]) == 0
        assert "p-space-3" in out_tw.read_text()
        assert '"space-3": "12px"' in (out_tw.parent / "tailwind.tokens.js").read_text()

    def test_cli_reports_token_error(self, tmp_path, capsys):
        src = tmp_path / "bad.oph"
        src.write_text(one_box("box pad:12px"), encoding="utf-8")
        assert main(["parse", str(src)]) == 1
        assert "pad:12px" in capsys.readouterr().err


class TestDashboardRegression:
    def test_dashboard_repeats_have_own_names(self):
        """dashboard.oph named white and black several times; each value survives."""
        doc = parse_file(REPO / "examples" / "dashboard-app" / "dashboard.oph")
        colors = {c.name: c.hex for c in doc.tokens.colors}
        assert colors["white"] == "#ffffff"
        assert colors["white-2"] == "#f5f5f5"
        assert colors["white-4"] == "#e6e6e6"
        assert colors["black"] == "#00000000"
        assert colors["black-5"] == "#131313"
        names = [c.name for c in doc.tokens.colors]
        assert len(names) == len(set(names))

    def test_figma_names_repeats(self):
        conv = FigmaConverter(FigmaOptions())
        for rgb in [(1, 1, 1), (0.96, 0.96, 0.96), (0.98, 0.98, 0.98), (0, 0, 0), (0.05, 0.05, 0.05)]:
            conv._extract_color({"r": rgb[0], "g": rgb[1], "b": rgb[2], "a": 1.0})
        names = [c.name for c in conv._colors.values()]
        assert names == ["white", "white-2", "white-3", "black", "black-2"]
        # and the section they produce parses
        tokens = conv._build_tokens()
        assert [c.name for c in parse(tokens.to_oph_section()).tokens.colors] == names
