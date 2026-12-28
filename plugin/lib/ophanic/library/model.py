"""The library's records: a component and its props."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Prop:
    name: str
    optional: bool = False
    type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"name": self.name}
        if self.optional:
            d["optional"] = True
        if self.type:
            d["type"] = self.type
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Prop":
        return cls(d["name"], bool(d.get("optional")), d.get("type"))


@dataclass
class Component:
    name: str
    path: str                      # relative to the project root, '/'-separated
    export: str = "named"          # "named" | "default" | "local" (defined in the file, not exported)
    props: list[Prop] = field(default_factory=list)
    props_type: str | None = None
    extends: list[str] = field(default_factory=list)
    purpose: str = ""
    purpose_source: str = "derived"  # "comment" | "props-doc" | "file" | "derived"
    uses: list[str] = field(default_factory=list)
    elements: list[str] = field(default_factory=list)
    kind: str = "function"
    line: int = 0
    framework: str = "react"
    drawing: str | None = None
    imported_by: int | None = None
    contracts: list[str] = field(default_factory=list)  # slots it's registered under (Inline, View…)

    def __post_init__(self) -> None:
        self._body = None  # (Source, span) for drawings; never serialized

    @property
    def prop_names(self) -> set[str]:
        return {p.name for p in self.props}

    def props_text(self, limit: int | None = None) -> str:
        names = [p.name + ("?" if p.optional else "") for p in self.props]
        names += ["..." + e.split("<")[0].split(".")[-1] for e in self.extends]
        if limit and len(names) > limit:
            names = names[:limit] + [f"+{len(names) - limit} more"]
        return ", ".join(names)

    def props_required_first(self, limit: int | None = None, types: bool = False, type_limit: int = 40) -> str:
        """Required props first, then optional ones; with types when asked (for warnings,
        where passing the right props is the point)."""
        ordered = [p for p in self.props if not p.optional] + [p for p in self.props if p.optional]
        def one(p: Prop) -> str:
            s = p.name + ("?" if p.optional else "")
            if types and p.type:
                t = p.type if len(p.type) <= type_limit else p.type[:type_limit - 1] + "…"
                s += f": {t}"
            return s
        names = [one(p) for p in ordered] + ["..." + e.split("<")[0].split(".")[-1] for e in self.extends]
        if limit and len(names) > limit:
            names = names[:limit] + [f"+{len(names) - limit} more"]
        return ", ".join(names)

    def import_hint(self) -> str:
        """How to import it: `import { X }` (named) or `import X` (default), from its file."""
        if self.export == "default":
            return f"`import {self.name}` from {self.path} (a default export, not named)"
        if self.export == "local":
            return (f"it's defined in {self.path} without an export: export it from there "
                    f"(`export function {self.name}`) and import it, or move it to its own file")
        return f"`import {{ {self.name} }}` from {self.path} (a named export, not default)"

    def usage_note(self) -> str:
        """One clause for a warning: the import and the props to pass."""
        note = self.import_hint()
        props = self.props_required_first(limit=8, types=True)
        if props:
            note += f"; props: {props}"
        return note

    def index_line(self) -> str:
        where = self.path + (", default" if self.export == "default" else ", local" if self.export == "local" else "")
        props = self.props_text(limit=8)
        head = f"◆{self.name} ({where})"
        if props:
            head += f" props: {props}"
        return f"{head}: {self.purpose}" if self.purpose else head

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "name": self.name, "path": self.path, "export": self.export, "kind": self.kind,
            "line": self.line, "props": [p.to_dict() for p in self.props],
        }
        if self.props_type:
            d["props_type"] = self.props_type
        if self.extends:
            d["extends"] = list(self.extends)
        d["purpose"] = self.purpose
        d["purpose_source"] = self.purpose_source
        if self.uses:
            d["uses"] = list(self.uses)
        if self.elements:
            d["elements"] = list(self.elements)
        if self.framework != "react":
            d["framework"] = self.framework
        if self.imported_by is not None:
            d["imported_by"] = self.imported_by
        if self.contracts:
            d["contracts"] = list(self.contracts)
        if self.drawing:
            d["drawing"] = self.drawing
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Component":
        return cls(
            name=d["name"], path=d["path"], export=d.get("export", "named"),
            props=[Prop.from_dict(p) for p in d.get("props", [])], props_type=d.get("props_type"),
            extends=list(d.get("extends", [])), purpose=d.get("purpose", ""),
            purpose_source=d.get("purpose_source", "derived"), uses=list(d.get("uses", [])),
            elements=list(d.get("elements", [])), kind=d.get("kind", "function"), line=d.get("line", 0),
            framework=d.get("framework", "react"), drawing=d.get("drawing"), imported_by=d.get("imported_by"),
            contracts=list(d.get("contracts", [])),
        )
