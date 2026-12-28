"""React/Tailwind adapter for Ophanic IR."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import json
import os
import re

from ..models import (
    Direction,
    LayoutNode,
    NodeType,
    OphanicDocument,
    BreakpointLayout,
    DesignTokens,
    color_var,
    radius_var,
    shadow_var,
    spacing_var,
    type_var,
)


@dataclass
class ReactOptions:
    """Options for React code generation."""

    indent: int = 2
    component_style: Literal["function", "arrow"] = "function"
    include_imports: bool = True
    tailwind: bool = True
    breakpoint_strategy: Literal["separate", "responsive"] = "separate"
    # How `prop:$token` styles come out: "css" gives style={{ var(--...) }}
    # with the vars in tokens.css; "tailwind" gives classes (p-space-3,
    # bg-surface) with the theme from to_tailwind_config.
    token_mode: Literal["css", "tailwind"] = "css"
    # A component library (ophanic.library.Library): ◆Names it has are
    # imported from their files instead of scaffolded. Import paths are
    # relative to import_base (the output file's directory), else the
    # project root.
    library: Any = None
    import_base: Path | None = None


def generate_tokens_css(doc: OphanicDocument) -> str | None:
    """tokens.css for a document: one :root block of its @tokens, or None."""
    if not doc.tokens:
        return None
    return doc.tokens.to_css_vars() + "\n"


def generate_tailwind_preset(doc: OphanicDocument) -> str | None:
    """A Tailwind preset extending the theme from @tokens, or None."""
    if not doc.tokens:
        return None
    extend = json.dumps(doc.tokens.to_tailwind_config(), indent=2)
    extend = extend.replace("\n", "\n    ")
    return (
        "// Tailwind preset from @tokens: presets: [require('./tailwind.tokens.js')]\n"
        f"module.exports = {{\n  theme: {{\n    extend: {extend},\n  }},\n}};\n"
    )


def token_classes(style: dict[str, str]) -> list[str]:
    """Tailwind classes for a node's token style (theme from @tokens)."""
    classes: list[str] = []
    for prop, name in style.items():
        if prop == "pad":
            classes.append(f"p-{name}")
        elif prop == "gap":
            classes.append(f"gap-{name}")
        elif prop == "tone":
            classes.append(f"bg-{name}")
        elif prop == "ink":
            classes.append(f"text-{name}")
        elif prop == "type":
            classes.extend([f"font-{name}", f"text-{name}"])
        elif prop == "radius":
            classes.append(f"rounded-{name}")
        elif prop == "border":
            classes.extend(["border", f"border-{name}"])
        elif prop == "shadow":
            classes.append(f"shadow-{name}")
    return classes


def token_style(style: dict[str, str], tokens: DesignTokens | None) -> dict[str, str]:
    """React inline style (camelCase key -> CSS value) for a node's token style."""
    out: dict[str, str] = {}
    for prop, name in style.items():
        if prop == "pad":
            out["padding"] = f"var({spacing_var(name)})"
        elif prop == "gap":
            out["gap"] = f"var({spacing_var(name)})"
        elif prop == "tone":
            out["background"] = f"var({color_var(name)})"
        elif prop == "ink":
            out["color"] = f"var({color_var(name)})"
        elif prop == "type":
            out["fontFamily"] = f"var({type_var(name, 'family')})"
            out["fontSize"] = f"var({type_var(name, 'size')})"
            out["fontWeight"] = f"var({type_var(name, 'weight')})"
            typo = next(
                (t for t in (tokens.typography if tokens else []) if t.name == name),
                None,
            )
            if typo is None or typo.line_height:
                out["lineHeight"] = f"var({type_var(name, 'line-height')})"
        elif prop == "radius":
            out["borderRadius"] = f"var({radius_var(name)})"
        elif prop == "border":
            out["border"] = f"1px solid var({color_var(name)})"
        elif prop == "shadow":
            out["boxShadow"] = f"var({shadow_var(name)})"
    return out


def generate_react(
    doc: OphanicDocument,
    options: ReactOptions | None = None,
) -> str:
    """Generate React/Tailwind code from an Ophanic document.

    Args:
        doc: Parsed Ophanic document
        options: Code generation options

    Returns:
        Generated React/JSX code as a string
    """
    if options is None:
        options = ReactOptions()

    generator = ReactGenerator(options)
    return generator.generate(doc)


class ReactGenerator:
    """Generates React code from Ophanic IR."""

    def __init__(self, options: ReactOptions):
        self.options = options
        self.indent_str = " " * options.indent
        self.tokens: DesignTokens | None = None

    def generate(self, doc: OphanicDocument) -> str:
        """Generate complete React code for the document."""
        parts: list[str] = []
        self.tokens = doc.tokens

        lib = self.options.library
        self.library_names: set[str] = set()
        library_imports: list[str] = []
        unknown: list[str] = []
        if lib is not None:
            from ..library.core import doc_component_names, mark_refs
            mark_refs(doc, lib)
            defined = {c.name for c in doc.components}
            for name in doc_component_names(doc) + [c.name for c in doc.components]:
                comp = lib.get(name)
                if comp is not None and name not in self.library_names:
                    self.library_names.add(name)
                    library_imports.append(self._import_line(comp, lib))
                elif comp is None and name not in defined and name not in unknown:
                    unknown.append(name)

        # Imports
        if self.options.include_imports:
            parts.append("import React from 'react';")
            if doc.tokens and self.options.token_mode == "css":
                parts.append("import './tokens.css';")
            if library_imports:
                if self.options.import_base is None:
                    parts.append("// Reused from the component library (paths from the project root; "
                                 "adjust to where this file lives):")
                else:
                    parts.append("// Reused from the component library:")
                parts.extend(library_imports)
            for name in unknown:
                parts.append(f"// ◆{name} isn't in the component library: build it, or swap in one that is.")
            parts.append("")

        # Main component (from first/primary breakpoint)
        if doc.breakpoints:
            main_bp = doc.breakpoints[0]
            component_name = self._to_component_name(doc.title or "Layout")
            parts.append(self._generate_component(component_name, main_bp))

        # Additional breakpoint components
        for bp in doc.breakpoints[1:]:
            bp_name = self._to_component_name(f"{doc.title or 'Layout'}_{bp.breakpoint}")
            parts.append("")
            parts.append(self._generate_component(bp_name, bp))

        # Component definitions (not for ones the codebase already has)
        for comp in doc.components:
            parts.append("")
            if comp.name in self.library_names:
                parts.append(f"// ◆{comp.name} already exists; imported above, not scaffolded.")
                continue
            parts.append(self._generate_component_def(comp.name, comp.states.get("default")))

        # Export
        if doc.breakpoints:
            main_name = self._to_component_name(doc.title or "Layout")
            parts.append("")
            parts.append(f"export default {main_name};")

        return "\n".join(parts)

    def _import_line(self, comp: Any, lib: Any) -> str:
        target = re.sub(r"\.[jt]sx?$", "", comp.path)
        if target.endswith("/index"):
            target = target[: -len("/index")]
        if self.options.import_base is not None:
            spec = os.path.relpath(Path(lib.root) / target, Path(self.options.import_base).resolve())
            spec = Path(spec).as_posix()
        else:
            spec = target
        if not spec.startswith("."):
            spec = "./" + spec
        name = self._to_component_name(comp.name)
        if comp.export == "default":
            return f"import {name} from '{spec}';"
        return f"import {{ {name} }} from '{spec}';"

    def _library_wrap(self, node: LayoutNode, inner: str, indent: str) -> str:
        """A library component drawn with children: the children go inside it."""
        name = self._to_component_name(node.name or "")
        return f"{indent}<{name}>\n{inner}\n{indent}</{name}>"

    def _generate_component(self, name: str, bp: BreakpointLayout) -> str:
        """Generate a React component from a breakpoint layout."""
        if self.options.component_style == "arrow":
            header = f"const {name} = () => {{"
        else:
            header = f"function {name}() {{"

        body = self._generate_jsx(bp.root, depth=1)

        return f"""{header}
{self.indent_str}return (
{body}
{self.indent_str});
}}"""

    def _generate_component_def(self, name: str, layout: LayoutNode | None) -> str:
        """Generate a component definition."""
        safe_name = self._to_component_name(name)

        if layout is None:
            # Empty placeholder
            return f"""function {safe_name}({{ ...props }}) {{
{self.indent_str}return <div {{...props}}>{name}</div>;
}}"""

        body = self._generate_jsx(layout, depth=1)

        return f"""function {safe_name}({{ ...props }}) {{
{self.indent_str}return (
{body}
{self.indent_str});
}}"""

    def _generate_jsx(self, node: LayoutNode, depth: int = 0) -> str:
        """Generate JSX for a layout node."""
        indent = self.indent_str * (depth + 1)

        if node.type == NodeType.COMPONENT_REF:
            safe_name = self._to_component_name(node.name or "Unknown")
            if node.style:
                return f"{indent}<div{self._attrs(node, '')}><{safe_name} /></div>"
            return f"{indent}<{safe_name} />"

        if node.type == NodeType.LABEL:
            # Simple label as a div
            content = self._escape_jsx(node.name or "")
            attrs = self._attrs(node, self._label_classes(node))
            return f"{indent}<div{attrs}>{content}</div>"

        if node.type == NodeType.TABLE:
            return self._generate_table_jsx(node, depth)

        # Container
        classes = self._get_container_classes(node)
        class_str = self._attrs(node, classes)

        if not node.children:
            return f"{indent}<div{class_str} />"

        children_jsx = "\n".join(
            self._generate_child_jsx(child, depth + 1, node.direction)
            for child in node.children
        )

        if node.ref and node.ref.get("library"):
            return self._library_wrap(node, children_jsx, indent)
        return f"{indent}<div{class_str}>\n{children_jsx}\n{indent}</div>"

    def _generate_child_jsx(
        self,
        node: LayoutNode,
        depth: int,
        parent_direction: Direction | None,
    ) -> str:
        """Generate JSX for a child node, including proportion styles."""
        indent = self.indent_str * (depth + 1)

        # Get proportion class
        proportion_class = self._get_proportion_class(node, parent_direction)

        if node.type == NodeType.COMPONENT_REF:
            safe_name = self._to_component_name(node.name or "Unknown")
            if proportion_class or node.style:
                attrs = self._attrs(node, proportion_class)
                return f"{indent}<div{attrs}><{safe_name} /></div>"
            return f"{indent}<{safe_name} />"

        if node.type == NodeType.LABEL:
            content = self._escape_jsx(node.name or "")
            classes = f"{self._label_classes(node)} {proportion_class}".strip()
            return f"{indent}<div{self._attrs(node, classes)}>{content}</div>"

        # Container with children
        container_classes = self._get_container_classes(node)
        if proportion_class:
            container_classes = f"{proportion_class} {container_classes}".strip()

        class_str = self._attrs(node, container_classes)

        if not node.children:
            return f"{indent}<div{class_str} />"

        children_jsx = "\n".join(
            self._generate_child_jsx(child, depth + 1, node.direction)
            for child in node.children
        )

        if node.ref and node.ref.get("library"):
            wrapped = self._library_wrap(node, children_jsx, indent + self.indent_str)
            return f"{indent}<div{class_str}>\n{wrapped}\n{indent}</div>"
        return f"{indent}<div{class_str}>\n{children_jsx}\n{indent}</div>"

    def _token_attrs(self, node: LayoutNode) -> tuple[str, str]:
        """(extra classes, ` style={{...}}` attribute) for a node's tokens."""
        if not node.style:
            return "", ""
        if self.options.token_mode == "tailwind":
            return " ".join(token_classes(node.style)), ""
        css = token_style(node.style, self.tokens)
        body = ", ".join(f"{k}: '{v}'" for k, v in css.items())
        return "", f" style={{{{ {body} }}}}"

    def _attrs(self, node: LayoutNode, classes: str) -> str:
        """className and style attributes for a node."""
        extra, style_attr = self._token_attrs(node)
        classes = f"{classes} {extra}".strip()
        class_str = f' className="{classes}"' if classes else ""
        return class_str + style_attr

    def _label_classes(self, node: LayoutNode) -> str:
        # A label's default padding gives way to a pad token
        return "" if "pad" in node.style else "p-4"

    def _get_container_classes(self, node: LayoutNode) -> str:
        """Get Tailwind classes for a container node."""
        if not self.options.tailwind:
            return ""

        classes = ["flex"]

        if node.direction == Direction.COLUMN:
            classes.append("flex-col")

        return " ".join(classes)

    def _get_proportion_class(
        self,
        node: LayoutNode,
        parent_direction: Direction | None,
    ) -> str:
        """Get Tailwind proportion class for a node."""
        if not self.options.tailwind:
            return ""

        if parent_direction == Direction.ROW and node.width_proportion:
            pct = round(node.width_proportion.value * 100)
            return f"w-[{pct}%]"

        if parent_direction == Direction.COLUMN and node.height_proportion:
            pct = round(node.height_proportion.value * 100)
            return f"h-[{pct}%]"

        return ""

    def _to_component_name(self, name: str) -> str:
        """Convert a name to a valid React component name (PascalCase).

        Preserves existing PascalCase in the input (e.g., MetricCard stays MetricCard).
        """
        # If already PascalCase (starts with uppercase, no spaces), return as-is
        if name and name[0].isupper() and " " not in name and "_" not in name:
            # Just remove any non-alphanumeric chars
            cleaned = "".join(c for c in name if c.isalnum())
            if cleaned:
                return cleaned

        # Otherwise, convert to PascalCase
        words = "".join(c if c.isalnum() or c in " _" else " " for c in name).split()
        return "".join(word.capitalize() for word in words) or "Component"

    def _generate_table_jsx(self, node: LayoutNode, depth: int) -> str:
        """Generate JSX for a table node."""
        indent = self.indent_str * (depth + 1)
        inner_indent = self.indent_str * (depth + 2)
        cell_indent = self.indent_str * (depth + 3)

        if not node.table_data or not node.table_data.rows:
            return f"{indent}<table />"

        lines = [f'{indent}<table className="w-full border-collapse">']

        # Separate header and body rows
        header_rows = [r for r in node.table_data.rows if r.is_header_row]
        body_rows = [r for r in node.table_data.rows if not r.is_header_row]

        # Table head
        if header_rows:
            lines.append(f"{inner_indent}<thead>")
            for row in header_rows:
                lines.append(f"{cell_indent}<tr>")
                for cell in row.cells:
                    content = self._escape_jsx(cell.content)
                    classes = "border px-4 py-2 bg-gray-100 font-semibold text-left"
                    lines.append(f'{cell_indent}  <th className="{classes}">{content}</th>')
                lines.append(f"{cell_indent}</tr>")
            lines.append(f"{inner_indent}</thead>")

        # Table body
        if body_rows:
            lines.append(f"{inner_indent}<tbody>")
            for row in body_rows:
                lines.append(f"{cell_indent}<tr>")
                for cell in row.cells:
                    content = self._escape_jsx(cell.content)
                    classes = "border px-4 py-2"
                    lines.append(f'{cell_indent}  <td className="{classes}">{content}</td>')
                lines.append(f"{cell_indent}</tr>")
            lines.append(f"{inner_indent}</tbody>")

        lines.append(f"{indent}</table>")
        return "\n".join(lines)

    def _escape_jsx(self, text: str) -> str:
        """Escape text for JSX content."""
        return (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("{", "&#123;")
            .replace("}", "&#125;")
        )
