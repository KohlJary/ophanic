#!/usr/bin/env python3
"""Copy the ophanic package into plugin/lib/ so the Claude Code plugin works
without a pip install (a marketplace install copies plugin/ only).

The package is pure standard library, so the copy runs anywhere python3 does.
Run this after changing ophanic/; a test fails while the copy is out of date.

    python scripts/vendor_plugin.py
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "ophanic"
DEST = REPO / "plugin" / "lib" / "ophanic"
SKIP_DIRS = {"tests", "__pycache__"}


def vendored_files(src: Path = SRC) -> list[Path]:
    out = []
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if any(part in SKIP_DIRS for part in rel.parts) or not p.is_file():
            continue
        if p.suffix in (".py", ".typed"):
            out.append(rel)
    return out


def main() -> int:
    if DEST.exists():
        shutil.rmtree(DEST)
    for rel in vendored_files():
        target = DEST / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SRC / rel, target)
    print(f"Vendored {len(vendored_files())} files into {DEST.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
