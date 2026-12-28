"""Main parser orchestration for Ophanic files."""

from __future__ import annotations

from pathlib import Path

from .models import (
    BreakpointLayout,
    ComponentDefinition,
    DetailView,
    LayoutNode,
    NodeType,
    OphanicDocument,
    DesignTokens,
    ColorToken,
    TypographyToken,
    ValueToken,
    STYLE_PROPS,
    TableData,
    TableRow,
    TableCell,
)
from .lexer import segment_document, DiagramSection, TableSection
from .box_detector import detect_boxes
from .hierarchy import build_hierarchy
from .proportion import calculate_proportions
from .errors import TokenError

import re

_TOKEN_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")

_KIND_SECTION = {
    "color": "# Colors",
    "typography": "# Typography",
    "spacing": "# Spacing",
    "radius": "# Radius",
    "shadow": "# Shadow",
}


def resolve_style(
    pairs: list[tuple[str, str]],
    tokens: DesignTokens | None,
    line: int | None = None,
) -> dict[str, str]:
    """Check a box's (prop, value) pairs against @tokens; return prop -> name.

    Raises TokenError for a literal value, an unknown prop, a malformed or
    undefined token, a token of the wrong kind, or a prop given twice.
    """
    props_list = ", ".join(STYLE_PROPS)
    style: dict[str, str] = {}
    for prop, value in pairs:
        written = f"{prop}:{value}"
        if prop not in STYLE_PROPS:
            raise TokenError(
                f"Unknown prop '{prop}' in '{written}'; props are: {props_list}",
                line=line,
            )
        kind = STYLE_PROPS[prop]
        if not value.startswith("$"):
            raise TokenError(
                f"'{written}' is a literal value; boxes take token names only. "
                f"Name it under {_KIND_SECTION[kind]} in @tokens and write "
                f"{prop}:$<name>",
                line=line,
            )
        name = value[1:]
        if not _TOKEN_NAME_RE.match(name):
            if prop == "type":
                msg = (
                    f"'{written}': type takes a whole typography token; "
                    f"give the variant its own token in @tokens"
                )
            else:
                msg = (
                    f"'{written}': '{name}' is not a token name "
                    f"(letters, digits, '-' and '_')"
                )
            raise TokenError(msg, line=line)
        if prop in style:
            raise TokenError(
                f"'{prop}' is set twice in one box ('{prop}:${style[prop]}' "
                f"and '{written}')",
                line=line,
            )
        found = tokens.kind_of(name) if tokens else None
        if found is None:
            raise TokenError(
                f"Token '${name}' in '{written}' isn't defined in @tokens "
                f"(add it under {_KIND_SECTION[kind]})",
                line=line,
            )
        if found != kind:
            raise TokenError(
                f"'{written}': {prop} takes a {kind} token, but '{name}' is a "
                f"{found} token",
                line=line,
            )
        style[prop] = name
    return style


def _resolve_tree(
    node: LayoutNode, section: DiagramSection, tokens: DesignTokens | None
) -> None:
    if node.raw_style:
        line = None
        if node.style_row is not None and 0 <= node.style_row < len(section.lines):
            line = section.lines[node.style_row][0]
        node.style = resolve_style(node.raw_style, tokens, line)
    for child in node.children:
        _resolve_tree(child, section, tokens)


def parse_diagram(
    section: DiagramSection, tokens: DesignTokens | None = None
) -> LayoutNode | None:
    """Parse a single diagram section into a layout tree.

    This is the core parsing pipeline:
    1. Get lines from section
    2. Detect boxes
    3. Build hierarchy
    4. Calculate proportions
    """
    lines = section.get_content()
    if not lines:
        return None

    # Detect all boxes
    boxes = detect_boxes(lines)
    if not boxes:
        return None

    # Build hierarchy from spatial containment
    root = build_hierarchy(boxes)
    if root is None:
        return None

    # Calculate proportions
    calculate_proportions(root)

    # Check token references against @tokens
    _resolve_tree(root, section, tokens)

    return root


def parse_table(table_section: TableSection) -> LayoutNode | None:
    """Parse a table section into a LayoutNode with TableData.

    Args:
        table_section: The lexed table section

    Returns:
        LayoutNode of type TABLE with table_data populated
    """
    if not table_section.rows:
        return None

    table_data = TableData()

    # Check if table has a header (separator row after first row)
    has_header = table_section.has_header()
    separator_idx = 1 if has_header else -1

    for i, row_cells in enumerate(table_section.rows):
        # Skip separator row
        if i == separator_idx and table_section.is_separator_row(row_cells):
            continue

        # Determine if this is a header row
        is_header_row = has_header and i == 0

        table_row = TableRow(is_header_row=is_header_row)
        for cell_text in row_cells:
            table_row.cells.append(TableCell(
                content=cell_text,
                is_header=is_header_row,
            ))

        table_data.rows.append(table_row)

    if not table_data.rows:
        return None

    return LayoutNode(
        type=NodeType.TABLE,
        name=table_section.name,
        table_data=table_data,
    )


def parse_tokens(tokens_section) -> DesignTokens | None:
    """Parse tokens section into DesignTokens model."""
    if not tokens_section:
        return None

    colors = []
    for name, hex_value in tokens_section.colors.items():
        colors.append(ColorToken(name=name, hex=hex_value))

    typography = []
    for name, spec in tokens_section.typography.items():
        # Parse "FontFamily / size / weight [/ lineHeight]"
        parts = [p.strip() for p in spec.split("/")]
        if len(parts) >= 3:
            typography.append(TypographyToken(
                name=name,
                font_family=parts[0],
                font_size=parts[1],
                font_weight=parts[2],
                line_height=parts[3] if len(parts) > 3 else None,
            ))
        elif len(parts) == 1:
            # Simple format: just store as-is
            typography.append(TypographyToken(
                name=name,
                font_family=parts[0],
                font_size="16px",
                font_weight=400,
            ))

    spacing = [ValueToken(n, v) for n, v in tokens_section.spacing.items()]
    radius = [ValueToken(n, v) for n, v in tokens_section.radius.items()]
    shadow = [ValueToken(n, v) for n, v in tokens_section.shadow.items()]

    if not (colors or typography or spacing or radius or shadow):
        return None

    return DesignTokens(
        colors=colors,
        typography=typography,
        spacing=spacing,
        radius=radius,
        shadow=shadow,
    )


def parse(text: str) -> OphanicDocument:
    """Parse Ophanic text into a document.

    Args:
        text: The raw text content of an .ophanic file

    Returns:
        OphanicDocument with breakpoints and component definitions
    """
    # Segment document into sections
    segments = segment_document(text)

    doc = OphanicDocument(title=segments.title)

    # Parse tokens if present
    if segments.tokens:
        doc.tokens = parse_tokens(segments.tokens)

    # Parse each breakpoint
    for bp_section in segments.breakpoints:
        for diagram in bp_section.diagrams:
            root = parse_diagram(diagram, doc.tokens)
            if root:
                layout = BreakpointLayout(
                    breakpoint=bp_section.name,
                    root=root,
                )
                doc.breakpoints.append(layout)

    # Parse each component
    for comp_section in segments.components:
        component = ComponentDefinition(name=comp_section.name)

        for state in comp_section.states:
            root = parse_diagram(state, doc.tokens)
            if root:
                component.states[state.tag] = root

        if component.states:
            doc.components.append(component)

    # Detail views (@detail:Name) go under the component they zoom into
    for detail in segments.details:
        root = parse_diagram(detail.diagram, doc.tokens)
        if root is None:
            continue
        component = next((c for c in doc.components if c.name == detail.name), None)
        if component is None:
            component = ComponentDefinition(name=detail.name)
            doc.components.append(component)
        component.details.append(DetailView(
            name=detail.name, root=root,
            annotations=dict(detail.annotations), within=detail.within,
        ))

    # Parse tables (as separate breakpoints with table layouts)
    for table_section in segments.tables:
        table_node = parse_table(table_section)
        if table_node:
            # Add table as a named breakpoint
            bp_name = table_section.name.lower().replace(" ", "-")
            doc.breakpoints.append(
                BreakpointLayout(breakpoint=bp_name, root=table_node)
            )

    return doc


def parse_file(path: str | Path) -> OphanicDocument:
    """Parse an Ophanic file from disk.

    Args:
        path: Path to .ophanic or .oph file

    Returns:
        OphanicDocument with breakpoints and component definitions

    Raises:
        FileNotFoundError: If file doesn't exist
        OphanicError: If parsing fails
    """
    path = Path(path)

    # Validate extension
    if path.suffix not in (".ophanic", ".oph"):
        # Allow it anyway, just warn conceptually
        pass

    text = path.read_text(encoding="utf-8")
    return parse(text)
