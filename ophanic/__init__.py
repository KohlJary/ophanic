"""Ophanic - Parse visual layout diagrams into structured IR."""

from importlib import import_module as _import_module

# Names load on first use (PEP 562), so `import ophanic.library` from a hook
# doesn't pay for the adapters (the Figma one pulls in urllib).
_LAZY = {
    "Direction": "models", "NodeType": "models", "BoundingBox": "models", "Proportion": "models",
    "LayoutNode": "models", "BreakpointLayout": "models", "ComponentDefinition": "models",
    "OphanicDocument": "models",
    "parse": "parser", "parse_file": "parser",
    "OphanicError": "errors", "UnclosedBoxError": "errors", "InvalidNestingError": "errors",
    "generate_react": "adapters.react", "ReactOptions": "adapters.react",
    "parse_react": "adapters.react_reverse", "generate_diagram": "adapters.react_reverse",
    "react_to_ophanic": "adapters.react_reverse", "ReverseOptions": "adapters.react_reverse",
}


def __getattr__(name):
    if name in _LAZY:
        value = getattr(_import_module(f".{_LAZY[name]}", __name__), name)
        globals()[name] = value
        return value
    raise AttributeError(f"module 'ophanic' has no attribute {name!r}")


__version__ = "1.2.0"
__all__ = [
    # Models
    "Direction",
    "NodeType",
    "BoundingBox",
    "Proportion",
    "LayoutNode",
    "BreakpointLayout",
    "ComponentDefinition",
    "OphanicDocument",
    # Parser
    "parse",
    "parse_file",
    # Errors
    "OphanicError",
    "UnclosedBoxError",
    "InvalidNestingError",
    # Forward Adapter (IR → React)
    "generate_react",
    "ReactOptions",
    # Reverse Adapter (React → IR → Ophanic)
    "parse_react",
    "generate_diagram",
    "react_to_ophanic",
    "ReverseOptions",
]
