"""Command-line interface for Ophanic parser."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .parser import parse_file
from .errors import OphanicError


def build_parser() -> argparse.ArgumentParser:
    """The CLI's parser (the plugin's slash commands mirror its subcommands)."""
    parser = argparse.ArgumentParser(
        prog="ophanic",
        description="Parse Ophanic layout files and generate code",
    )
    from . import __version__
    parser.add_argument("--version", action="version", version=f"ophanic {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # parse command
    parse_cmd = subparsers.add_parser(
        "parse",
        help="Parse an Ophanic file to JSON IR",
    )
    parse_cmd.add_argument(
        "file",
        type=Path,
        help="Path to .ophanic or .oph file",
    )
    parse_cmd.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output file (default: stdout)",
    )
    parse_cmd.add_argument(
        "--pretty",
        action="store_true",
        help="Pretty-print JSON output",
    )
    parse_cmd.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate without producing output",
    )
    parse_cmd.add_argument(
        "--expand", nargs="?", type=int, const=-1, default=None, metavar="DEPTH",
        help="Inline each ◆Name's own drawing into the tree, DEPTH references deep (default: all)",
    )
    _library_args(parse_cmd)

    # generate command
    gen_cmd = subparsers.add_parser(
        "generate",
        help="Generate code from an Ophanic file",
    )
    gen_cmd.add_argument(
        "file",
        type=Path,
        help="Path to .ophanic or .oph file",
    )
    gen_cmd.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output file (default: stdout)",
    )
    gen_cmd.add_argument(
        "--target",
        choices=["react"],
        default="react",
        help="Target framework (default: react)",
    )
    gen_cmd.add_argument(
        "--no-tailwind",
        action="store_true",
        help="Don't include Tailwind CSS classes",
    )
    gen_cmd.add_argument(
        "--tailwind",
        action="store_true",
        help=(
            "Token styles (prop:$token) as Tailwind classes with a theme "
            "preset (tailwind.tokens.js), instead of CSS vars (tokens.css)"
        ),
    )
    _library_args(gen_cmd)

    # reverse command (unified: auto-detects CSS Modules vs Tailwind)
    rev_cmd = subparsers.add_parser(
        "reverse",
        help="Convert React/JSX code to Ophanic diagram",
    )
    rev_cmd.add_argument(
        "file",
        type=Path,
        help="Path to .jsx or .tsx file",
    )
    rev_cmd.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output file (default: stdout)",
    )
    rev_cmd.add_argument(
        "--css",
        type=Path,
        help="Path to CSS file (auto-detected from imports)",
    )
    rev_cmd.add_argument(
        "--tailwind",
        action="store_true",
        help="Force Tailwind parsing (skip CSS file detection)",
    )
    rev_cmd.add_argument(
        "--width",
        type=int,
        default=80,
        help="Diagram width in characters (default: 80)",
    )

    # 'analyze' is an alias for 'reverse' (backwards compatibility)
    analyze_cmd = subparsers.add_parser(
        "analyze",
        help="(Alias for 'reverse') Convert React/JSX to Ophanic diagram",
    )
    analyze_cmd.add_argument("file", type=Path, help="Path to .tsx/.jsx file")
    analyze_cmd.add_argument("--css", type=Path, help="Path to CSS file")
    analyze_cmd.add_argument("-o", "--output", type=Path, help="Output file")
    analyze_cmd.add_argument("--width", type=int, default=80, help="Diagram width")

    # figma command
    figma_cmd = subparsers.add_parser(
        "figma",
        help="Import a Figma file to Ophanic diagram",
    )
    figma_cmd.add_argument(
        "file_key",
        help="Figma file key or URL (e.g., abc123XYZ or https://figma.com/file/abc123XYZ/...)",
    )
    figma_cmd.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output file (default: stdout)",
    )
    figma_cmd.add_argument(
        "--token",
        help="Figma personal access token (or set FIGMA_TOKEN env var)",
    )
    figma_cmd.add_argument(
        "--width",
        type=int,
        default=80,
        help="Diagram width in characters (default: 80)",
    )
    figma_cmd.add_argument(
        "--depth",
        type=int,
        help="Limit traversal depth (default: full tree)",
    )
    figma_cmd.add_argument(
        "--node",
        dest="node_ids",
        action="append",
        help="Specific node ID to fetch (can be repeated)",
    )
    figma_cmd.add_argument(
        "--page",
        dest="pages",
        action="append",
        help="Filter by page name (can be repeated)",
    )
    figma_cmd.add_argument(
        "--tokens",
        choices=["css", "tailwind", "json"],
        help="Output only design tokens in specified format",
    )
    figma_cmd.add_argument(
        "--no-cache",
        action="store_true",
        help="Bypass cache and fetch fresh data",
    )
    figma_cmd.add_argument(
        "--json",
        type=Path,
        help="Use local Figma JSON file instead of fetching (for rate limit bypass)",
    )

    # tokens command - extract tokens from .oph files
    tokens_cmd = subparsers.add_parser(
        "tokens",
        help="Extract design tokens from .oph file to CSS or Tailwind config",
    )
    tokens_cmd.add_argument(
        "file",
        type=Path,
        help="Path to .oph file",
    )
    tokens_cmd.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output file (default: stdout)",
    )
    tokens_cmd.add_argument(
        "--format",
        choices=["css", "tailwind", "json"],
        default="css",
        help="Output format (default: css)",
    )

    draw_cmd = subparsers.add_parser(
        "draw",
        help="Render an indented outline as an Ophanic drawing (write the tree, get the boxes)",
    )
    draw_cmd.add_argument("file", nargs="?", type=Path, help="Outline file (default: stdin)")
    draw_cmd.add_argument("-o", "--output", type=Path, help="Output .oph file (default: stdout)")
    draw_cmd.add_argument("--no-check", action="store_true", help="Skip the parse check")
    draw_cmd.add_argument("--split", type=Path, metavar="DIR",
                          help="Write the drawing plus one Name.oph per `Name >` box into DIR")
    _library_args(draw_cmd)

    from .edit import __doc__ as edit_help
    edit_cmd = subparsers.add_parser(
        "edit",
        help="Change an outline with commands (move X left of Y, swap, add, remove, size, undo) and redraw it",
        description=edit_help, formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    edit_cmd.add_argument("file", type=Path, help="Outline file, changed in place")
    edit_cmd.add_argument("commands", nargs="*", help="Commands, `;` between them (default: stdin, one per line)")
    edit_cmd.add_argument("-o", "--output", type=Path, help="Output .oph file (default: stdout)")

    from .tell import __doc__ as tell_help
    tell_cmd = subparsers.add_parser(
        "tell",
        help="Write a settled outline out as build instructions, for the model that builds the page",
        description=tell_help, formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    tell_cmd.add_argument("file", nargs="?", type=Path, help="Outline file (default: stdin)")

    lib_cmd = subparsers.add_parser(
        "library",
        help="Index the UI components this codebase already has (layouts/library.json and .md)",
    )
    lib_cmd.add_argument("srcs", nargs="*", type=Path, help="Source directories (default: src/, else the project)")
    lib_cmd.add_argument("-o", "--out", type=Path, help="Output directory (default: layouts/ at the project root)")
    lib_cmd.add_argument("--root", type=Path,
                         help="Project root the paths are relative to (default: the output directory's parent)")
    lib_cmd.add_argument("--drawings", action="store_true", help="Also draw a tiny box per simple component (library.oph)")
    lib_cmd.add_argument("--include-tests", action="store_true", help="Scan test files and directories too")
    lib_cmd.add_argument("--include-stories", action="store_true", help="Scan Storybook stories too")
    lib_cmd.add_argument("--dupes", action="store_true", help="Report likely duplicate components instead of writing the index")
    lib_cmd.add_argument("--json", action="store_true", help="With --dupes: the report as JSON")
    lib_cmd.add_argument("--keep-in-repo", action="store_true",
                         help="Keep the index in layouts/ (in git) from now on: writes library = \"repo\" to .ophanic.toml")
    lib_cmd.add_argument("-q", "--quiet", action="store_true", help="No summary")

    dupes_cmd = subparsers.add_parser(
        "dupes",
        help="Components that look built more than once, with a suggested keeper (report only)",
    )
    dupes_cmd.add_argument("srcs", nargs="*", type=Path, help="Source directories (default: src/, else the project)")
    dupes_cmd.add_argument("--json", action="store_true", help="The report as JSON")
    dupes_cmd.add_argument("--limit", type=int, default=0, help="Show at most N groups")
    dupes_cmd.add_argument("--bar", type=float, default=None, help="Confidence a pair needs (default 0.45)")
    dupes_cmd.add_argument("--include-tests", action="store_true", help=argparse.SUPPRESS)
    dupes_cmd.add_argument("--include-stories", action="store_true", help=argparse.SUPPRESS)

    check_cmd = subparsers.add_parser(
        "check",
        help="List ◆Names in a drawing that aren't in the component library, with near matches",
    )
    check_cmd.add_argument("file", type=Path, help="Path to .oph file")
    check_cmd.add_argument("--library", type=Path, help="library.json to use (default: found from the file)")
    check_cmd.add_argument("--strict", action="store_true", help="Exit 1 when any ◆Name isn't in the library")
    check_cmd.add_argument("--json", action="store_true", help="The result as JSON")

    see_cmd = subparsers.add_parser(
        "see",
        help="Render a page and show what was built as a tile map; with --against, how it differs from a drawing",
    )
    see_cmd.add_argument("target", help="A URL or an .html file")
    see_cmd.add_argument("--widths", default="1280,390", help="Viewport widths, comma-separated (default: 1280,390)")
    see_cmd.add_argument("--cols", type=int, default=64, help="Map width in characters (default: 64)")
    see_cmd.add_argument("--max-rows", type=int, default=40, help="Most rows a map gets (default: 40)")
    see_cmd.add_argument("--select", help="CSS selectors for the components (instead of data-c tags or the landmark heuristic)")
    see_cmd.add_argument("--depth", type=int, default=3, help="Nesting depth for the untagged heuristic (default: 3)")
    see_cmd.add_argument("--state", action="append", default=[], metavar="NAME=JS",
                         help="Run JS before capture to show a state (e.g. open=\"document.querySelector('#menu').click()\"); repeatable")
    see_cmd.add_argument("--against", type=Path, help="A drawing (.oph) to compare the build with")
    see_cmd.add_argument("--tolerance", type=float, default=0.10,
                         help="How far a width share may be off before it's a difference (default: 0.10)")
    see_cmd.add_argument("--backend", choices=["auto", "playwright", "cdp"], default="auto", help=argparse.SUPPRESS)
    see_cmd.add_argument("--json", action="store_true", help="JSON for tools")

    # zoom: nesting (component references, @detail views)
    zoom_cmd = subparsers.add_parser(
        "zoom",
        help="Overview of a drawing with nested regions collapsed, or the drawing of one ◆Name",
    )
    zoom_cmd.add_argument("file", type=Path, help="Path to .oph file")
    zoom_cmd.add_argument("name", nargs="?", help="Component to open (default: the overview)")
    zoom_cmd.add_argument("--depth", type=int, default=None,
                          help="Levels to open below it (default: overview 0, a ◆Name as drawn)")
    zoom_cmd.add_argument("-b", "--breakpoint", help="Only this breakpoint")
    _library_args(zoom_cmd)

    # atlas (ophanic/atlas/cli.py)
    from .atlas.cli import add_parsers as _atlas_parsers
    _atlas_parsers(subparsers)

    hook_cmd = subparsers.add_parser("hook", help=argparse.SUPPRESS)
    hook_cmd.add_argument("event", choices=["prompt", "post", "pre", "session", "atlas"])
    return parser


def main(args: list[str] | None = None) -> int:
    """Main CLI entry point."""
    parser = build_parser()
    parsed = parser.parse_args(args)

    if parsed.command == "parse":
        return _handle_parse(parsed)
    if parsed.command == "generate":
        return _handle_generate(parsed)
    if parsed.command in ("reverse", "analyze"):
        return _handle_reverse(parsed)
    if parsed.command == "figma":
        return _handle_figma(parsed)
    if parsed.command == "tokens":
        return _handle_tokens(parsed)
    if parsed.command == "draw":
        return _handle_draw(parsed)
    if parsed.command == "edit":
        return _handle_edit(parsed)
    if parsed.command == "tell":
        from .draw import DrawError
        from .tell import tell
        try:
            print(tell(parsed.file.read_text() if parsed.file else sys.stdin.read()), end="")
        except (DrawError, OSError) as e:
            print(f"tell: {e}", file=sys.stderr)
            return 1
        return 0
    if parsed.command == "library":
        return _handle_library(parsed)
    if parsed.command == "dupes":
        parsed.dupes = True
        parsed.keep_in_repo = False
        return _handle_library(parsed)
    if parsed.command == "check":
        return _handle_check(parsed)
    if parsed.command in ("atlas", "query"):
        from .atlas import cli as atlas_cli
        return atlas_cli.handle(parsed) if parsed.command == "atlas" else atlas_cli.handle_query(parsed)
    if parsed.command == "hook":
        return _handle_hook(parsed)
    if parsed.command == "see":
        return _handle_see(parsed)
    if parsed.command == "zoom":
        return _handle_zoom(parsed)

    return 0


def _handle_parse(args: argparse.Namespace) -> int:
    """Handle the parse command."""
    try:
        document = parse_file(args.file)
        lib = _find_lib(args, args.file)
        if lib is not None:
            from .library import mark_refs
            mark_refs(document, lib)
        _nest_parse(args, document, lib)

        if args.validate_only:
            print(f"Valid: {args.file}")
            return 0

        indent = 2 if args.pretty else None
        output = document.to_json(indent=indent)

        if args.output:
            args.output.write_text(output, encoding="utf-8")
            print(f"Written to: {args.output}")
        else:
            print(output)

        return 0

    except OphanicError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    except FileNotFoundError:
        print(f"Error: File not found: {args.file}", file=sys.stderr)
        return 1


def _handle_generate(args: argparse.Namespace) -> int:
    """Handle the generate command."""
    try:
        from .adapters.react import (
            generate_react,
            generate_tailwind_preset,
            generate_tokens_css,
            ReactOptions,
        )

        if args.tailwind and args.no_tailwind:
            print("Error: --tailwind and --no-tailwind conflict", file=sys.stderr)
            return 1

        document = parse_file(args.file)

        if args.target == "react":
            token_mode = "tailwind" if args.tailwind else "css"
            options = ReactOptions(
                tailwind=not args.no_tailwind, token_mode=token_mode,
                library=_find_lib(args, args.file),
                import_base=args.output.parent.resolve() if args.output else None,
            )
            output = generate_react(document, options)
            if token_mode == "tailwind":
                companion_name = "tailwind.tokens.js"
                companion = generate_tailwind_preset(document)
            else:
                companion_name = "tokens.css"
                companion = generate_tokens_css(document)
        else:
            print(f"Error: Unknown target: {args.target}", file=sys.stderr)
            return 1

        if args.output:
            args.output.write_text(output, encoding="utf-8")
            print(f"Written to: {args.output}")
            if companion:
                companion_path = args.output.parent / companion_name
                companion_path.write_text(companion, encoding="utf-8")
                print(f"Written to: {companion_path}")
        else:
            print(output)
            if companion:
                print()
                comment = "/* {} */" if companion_name.endswith(".css") else "// {}"
                print(comment.format(companion_name))
                print(companion, end="")

        return 0

    except OphanicError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    except FileNotFoundError:
        print(f"Error: File not found: {args.file}", file=sys.stderr)
        return 1


def _detect_css_file(jsx_path: Path, jsx_content: str) -> Path | None:
    """Auto-detect CSS file from JSX imports.

    Looks for patterns like:
    - import './Component.css'
    - import styles from './Component.module.css'
    - import '../styles/Component.css'
    """
    import re

    # Match CSS imports
    patterns = [
        r"import\s+['\"]([^'\"]+\.css)['\"]",  # import './file.css'
        r"import\s+\w+\s+from\s+['\"]([^'\"]+\.css)['\"]",  # import styles from './file.css'
    ]

    for pattern in patterns:
        match = re.search(pattern, jsx_content)
        if match:
            css_import = match.group(1)
            # Resolve relative path
            css_path = (jsx_path.parent / css_import).resolve()
            if css_path.exists():
                return css_path

    # Fallback: check for same-name CSS file
    css_same_name = jsx_path.with_suffix(".css")
    if css_same_name.exists():
        return css_same_name

    return None


def _handle_reverse(args: argparse.Namespace) -> int:
    """Handle the reverse command (unified CSS Modules + Tailwind)."""
    try:
        from .adapters.react_reverse import ReverseOptions

        jsx_path: Path = args.file
        jsx_content = jsx_path.read_text(encoding="utf-8")
        options = ReverseOptions(diagram_width=args.width)

        # Determine which parser to use
        use_tailwind = getattr(args, "tailwind", False)
        css_path = getattr(args, "css", None)

        if not use_tailwind and css_path is None:
            # Auto-detect CSS file
            css_path = _detect_css_file(jsx_path, jsx_content)

        if css_path is not None and not use_tailwind:
            # Use CSS Modules analyzer
            from .adapters.component_analyzer import component_to_ophanic

            output = component_to_ophanic(
                jsx_path,
                css_path=css_path,
                options=options,
            )
        else:
            # Use Tailwind parser
            from .adapters.react_reverse import react_to_ophanic

            output = react_to_ophanic(jsx_content, options)

        if args.output:
            args.output.write_text(output, encoding="utf-8")
            print(f"Written to: {args.output}")
        else:
            print(output)

        return 0

    except FileNotFoundError:
        print(f"Error: File not found: {args.file}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def _handle_figma(args: argparse.Namespace) -> int:
    """Handle the figma command."""
    try:
        from .adapters.figma import (
            figma_to_diagram,
            figma_to_ophanic,
            FigmaOptions,
            FigmaAPIError,
            FigmaConverter,
        )
        from .adapters.react_reverse import DiagramGenerator, ReverseOptions
        import json as json_module

        options = FigmaOptions(
            token=args.token,
            depth=args.depth,
            node_ids=args.node_ids or [],
            include_pages=args.pages or [],
            diagram_width=args.width,
            use_cache=not args.no_cache,
        )

        # If --json flag, load from local file instead of API
        if args.json:
            print(f"Loading from local JSON: {args.json}")
            file_data = json_module.loads(args.json.read_text(encoding="utf-8"))
            converter = FigmaConverter(options)
            doc = converter.convert(file_data)

            if args.tokens:
                if not doc.tokens:
                    print("No design tokens found in file.", file=sys.stderr)
                    return 1
                if args.tokens == "css":
                    output = doc.tokens.to_css_vars()
                elif args.tokens == "tailwind":
                    output = json_module.dumps(doc.tokens.to_tailwind_config(), indent=2)
                else:
                    output = json_module.dumps(doc.tokens.to_dict(), indent=2)
            else:
                max_depth = options.depth if options.depth else 4
                reverse_opts = ReverseOptions(
                    diagram_width=options.diagram_width,
                    max_nesting_depth=max_depth,
                )
                generator = DiagramGenerator(reverse_opts)
                output = generator.generate(doc)
        else:
            # Fetch from Figma API
            if args.tokens:
                doc = figma_to_ophanic(args.file_key, options)
                if not doc.tokens:
                    print("No design tokens found in file.", file=sys.stderr)
                    return 1

                if args.tokens == "css":
                    output = doc.tokens.to_css_vars()
                elif args.tokens == "tailwind":
                    output = json_module.dumps(doc.tokens.to_tailwind_config(), indent=2)
                else:  # json
                    output = json_module.dumps(doc.tokens.to_dict(), indent=2)
            else:
                output = figma_to_diagram(args.file_key, options)

        if args.output:
            args.output.write_text(output, encoding="utf-8")
            print(f"Written to: {args.output}")
        else:
            print(output)

        return 0

    except FigmaAPIError as e:
        print(f"Figma API error: {e.message}", file=sys.stderr)
        return 1
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def _handle_tokens(args: argparse.Namespace) -> int:
    """Handle the tokens command - extract tokens from .oph files."""
    import json

    try:
        doc = parse_file(args.file)

        if not doc.tokens:
            print(f"No @tokens section found in {args.file}", file=sys.stderr)
            return 1

        if args.format == "css":
            output = doc.tokens.to_css_vars()
        elif args.format == "tailwind":
            output = json.dumps(doc.tokens.to_tailwind_config(), indent=2)
        else:  # json
            output = json.dumps(doc.tokens.to_dict(), indent=2)

        if args.output:
            args.output.write_text(output, encoding="utf-8")
            print(f"Written to: {args.output}")
        else:
            print(output)

        return 0

    except FileNotFoundError:
        print(f"File not found: {args.file}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def _handle_draw(args) -> int:
    from .draw import WARNINGS, DrawError, draw
    if args.split:
        return _draw_split(args)
    try:
        src = args.file.read_text() if args.file else sys.stdin.read()
        out = draw(src, check=not args.no_check)
        for w in WARNINGS:
            print(f"draw: note: {w}", file=sys.stderr)
    except FileNotFoundError:
        print(f"File not found: {args.file}", file=sys.stderr)
        return 1
    except DrawError as e:
        print(f"draw: {e}", file=sys.stderr)
        return 1
    if args.output:
        args.output.write_text(out)
    else:
        print(out, end="")
    if not args.no_check:
        anchor = args.output or args.file or Path.cwd()
        lib = _find_lib(args, anchor)
        if lib is not None:
            from .parser import parse
            from .library import check_doc
            result = check_doc(parse(out), lib)
            summary = f"library: {len(result.reused)} reused"
            if result.reused:
                summary += " (" + ", ".join(f"◆{n}" for n in result.reused) + ")"
            if result.missing or result.declared:
                summary += f", {len(result.missing) + len(result.declared)} new"
            print(summary, file=sys.stderr)
            for line in result.lines(lib):
                print(line, file=sys.stderr)
    return 0


def _handle_edit(args) -> int:
    from .draw import WARNINGS, DrawError, draw
    from .edit import NOTES, edit_file, split_commands
    commands = split_commands("\n".join(args.commands) if args.commands else sys.stdin.read())
    try:
        out = draw(edit_file(args.file, commands))
    except FileNotFoundError:
        print(f"File not found: {args.file}", file=sys.stderr)
        return 1
    except DrawError as e:
        print(f"edit: {e}\nNothing was changed.", file=sys.stderr)
        return 1
    for w in ([] if commands == ["undo"] else NOTES) + WARNINGS:
        print(f"edit: note: {w}", file=sys.stderr)
    if args.output:
        args.output.write_text(out)
    else:
        print(out, end="")
    return 0


def _library_args(cmd) -> None:
    cmd.add_argument("--library", type=Path,
                     help="Component library (library.json) to match ◆Names against (default: found from the file)")
    cmd.add_argument("--no-library", action="store_true", help="Don't look for a component library")


def _find_lib(args, anchor):
    """The component library for a command: --library, else found from anchor."""
    if getattr(args, "no_library", False):
        return None
    from .library import find_library, load_library
    path = getattr(args, "library", None)
    try:
        if path is None:
            path = find_library(Path(anchor) if anchor else Path.cwd())
        return load_library(path) if path else None
    except (OSError, ValueError) as e:
        print(f"Warning: couldn't read the component library {path}: {e}", file=sys.stderr)
        return None


def _handle_library(args) -> int:
    import json
    import time
    from .library import scan, write_library
    from .library.auto import default_sources, keep_in_repo, project_root, settings
    from .library.dupes import find_dupes, render_text

    root = project_root(Path.cwd())
    cfg = settings(root)
    if getattr(args, "keep_in_repo", False):
        path = keep_in_repo(root)
        print(f"Wrote library = \"repo\" to {path}: the index now lives in {cfg['dir']}/ and stays in git.")
    if args.srcs:
        missing = [s for s in args.srcs if not s.exists()]
        if missing:
            print(f"Error: not found: {', '.join(map(str, missing))}", file=sys.stderr)
            return 1
        srcs = list(args.srcs)
    else:
        srcs = default_sources(root, cfg)
    out = getattr(args, "out", None) or (root / cfg["dir"])
    lib_root = (getattr(args, "root", None) or Path(out).resolve().parent).resolve()
    start = time.perf_counter()
    lib = scan(srcs, lib_root, args.include_tests, args.include_stories)
    if args.dupes:
        bar = getattr(args, "bar", None)
        groups = find_dupes(lib, bar=bar) if bar is not None else find_dupes(lib)
        if getattr(args, "limit", 0):
            groups = groups[: args.limit]
        if args.json:
            print(json.dumps(groups, indent=1, ensure_ascii=False))
        else:
            print(render_text(groups), end="")
        return 0
    lib.dupes = find_dupes(lib)
    changed = write_library(lib, out, drawings=args.drawings, dupes_md=True)
    took = time.perf_counter() - start
    if not args.quiet:
        names = ", ".join(str(Path(os.path.relpath(p, Path.cwd())))
                          for p in sorted(Path(out).glob("library*")))
        state = "updated" if changed else "unchanged"
        n_local = len(lib.local)
        local = f" (+{n_local} local, defined in a file without an export)" if n_local else ""
        print(f"Indexed {len(lib.reusable)} components{local} from {len(lib.files)} files in {took:.2f}s "
              f"({state}): {names}")
        from .library.dupes import HEADS_UP_BAR
        strong = [g for g in lib.dupes if g["confidence"] >= HEADS_UP_BAR and g["kind"] == "duplicate"]
        if strong:
            print(f"{len(strong)} group(s) look built more than once: `ophanic dupes` for the report.")
    return 0


def _handle_check(args) -> int:
    import json
    from .library import check_doc
    try:
        doc = parse_file(args.file)
    except FileNotFoundError:
        print(f"Error: File not found: {args.file}", file=sys.stderr)
        return 1
    except OphanicError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    lib = _find_lib(args, args.file)
    unresolved = _nest_check(args, doc, lib)
    if lib is None:
        print("No component library found. Index this project first: `ophanic library` "
              "(or /ophanic:library in Claude Code).", file=sys.stderr)
        return 1
    result = check_doc(doc, lib)
    if args.json:
        print(json.dumps({
            "reused": result.reused, "declared": result.declared,
            "missing": [{"name": n, "suggestions": [{"name": c.name, "path": c.path, "score": round(sc, 2)}
                                                    for c, sc, _ in sugg]} for n, sugg in result.missing],
            **({"unresolved": unresolved} if unresolved else {}),
        }, indent=1, ensure_ascii=False))
    else:
        total = len(result.reused) + len(result.missing) + len(result.declared)
        print(f"{args.file}: {total} components, {len(result.reused)} in the library, "
              f"{len(result.missing)} not, {len(result.declared)} new by design")
        for line in result.lines(lib):
            print(line)
    return 1 if (args.strict and (result.missing or unresolved)) else 0


# ---- nesting: component references, @detail views, zoom ----------------------

def _nest_parse(args, document, lib) -> None:
    """parse: mark ◆Names that have drawings of their own; --expand inlines them."""
    from .nest import Resolver, expand, mark_drawings
    resolver = Resolver.for_library(lib)
    mark_drawings(document, args.file, resolver)
    if args.expand is not None:
        depth = None if args.expand < 0 else args.expand
        for cycle in expand(document, args.file, resolver, depth):
            print(f"parse: cycle, not expanded: {cycle}", file=sys.stderr)


def _nest_check(args, doc, lib) -> list[str]:
    """check: `◆Name ▸` says Name has its own drawing; flag the ones not found.
    Prints them unless --json (then they go in the JSON)."""
    from .nest import Resolver, mark_drawings
    names: list[str] = []
    for node in mark_drawings(doc, args.file, Resolver.for_library(lib)):
        if node.name not in names:
            names.append(node.name)
    if names and not args.json:
        for n in names:
            print(f"  ◆{n} ▸: has no drawing of its own (no {n}.oph next to it or in layouts/, "
                  f"no ## ◆{n} section here or in library.oph)")
    return names


def _handle_zoom(args) -> int:
    from .nest import Resolver, zoom
    try:
        resolver = Resolver.for_library(_find_lib(args, args.file))
        print(zoom(args.file, args.name, args.depth, args.breakpoint, resolver), end="")
    except FileNotFoundError:
        print(f"Error: File not found: {args.file}", file=sys.stderr)
        return 1
    except (ValueError, OphanicError) as e:  # ZoomError and DrawError are ValueErrors
        print(f"zoom: {e}", file=sys.stderr)
        return 1
    return 0


def _draw_split(args) -> int:
    from .draw import WARNINGS, DrawError, draw_split
    try:
        src = args.file.read_text() if args.file else sys.stdin.read()
        stem = args.output.stem if args.output else (args.file.stem if args.file else None)
        files = draw_split(src, stem, check=not args.no_check)
    except FileNotFoundError:
        print(f"File not found: {args.file}", file=sys.stderr)
        return 1
    except DrawError as e:
        print(f"draw: {e}", file=sys.stderr)
        return 1
    for w in WARNINGS:
        print(f"draw: note: {w}", file=sys.stderr)
    args.split.mkdir(parents=True, exist_ok=True)
    for i, (name, text) in enumerate(files.items()):
        target = args.output if (i == 0 and args.output) else args.split / name
        target.write_text(text)
        print(f"Written to: {target}")
    return 0


def _handle_see(args) -> int:
    import json as json_module
    from . import see as see_mod

    try:
        widths = [int(w) for w in str(args.widths).replace(" ", "").split(",") if w]
        states = [see_mod.parse_state(s) for s in args.state]
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    if not widths or any(w < 100 for w in widths):
        print("Error: --widths takes pixel widths of 100 or more, e.g. 1280,390", file=sys.stderr)
        return 2
    if args.against and not args.against.is_file():
        print(f"Error: no drawing at {args.against}", file=sys.stderr)
        return 2
    try:
        res = see_mod.see(args.target, widths=widths, states=states, select=args.select, cols=args.cols,
                          max_rows=args.max_rows, depth=args.depth,
                          against=str(args.against) if args.against else None,
                          tolerance=args.tolerance, backend=args.backend)
    except see_mod.BrowserMissing as e:
        print(str(e))
        return 3
    except FileNotFoundError as e:
        print(f"Error: no such file: {e}", file=sys.stderr)
        return 2
    except OphanicError as e:
        print(f"Error in the drawing: {e}", file=sys.stderr)
        return 1
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    print(json_module.dumps(res.to_dict(), indent=1) if args.json else res.text())
    return 0


def _hook_cap(data: dict) -> int:
    """The room the plugin left for the library (it shares ~4k with the atlas)."""
    from .library.auto import INJECT_CAP
    try:
        return max(1200, min(INJECT_CAP, int(data.get("ophanic_cap") or INJECT_CAP)))
    except (TypeError, ValueError):
        return INJECT_CAP


def _handle_hook(args) -> int:
    """For the Claude Code plugin: read the hook's JSON on stdin, print the
    context to add (plain text), or nothing. Never fails loudly."""
    import json
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0
    try:
        from .library import auto
        if args.event in ("pre", "session", "atlas"):
            from .atlas import hooks as atlas_hooks
            out = atlas_hooks.context(args.event, data)
        elif args.event == "prompt":
            out = auto.prompt_context(Path(data.get("cwd") or Path.cwd()), data.get("session_id", ""),
                                     prompt=data.get("prompt") or "", cap=_hook_cap(data))
        else:
            ti = data.get("tool_input") or {}
            fp = ti.get("file_path")
            out = auto.post_write_context(Path(fp)) if fp else ""
        if out:
            print(out)
    except Exception:  # noqa: BLE001  a hook must never break a session
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
