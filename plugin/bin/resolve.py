"""Find a working Ophanic for the plugin: one resolver for hooks and commands.

Order:
  1. `ophanic` on PATH, if it's new enough (it has these commands)
  2. the copy vendored in this plugin (plugin/lib, pure Python, always the
     plugin's own version)
  3. `uvx --from ophanic>=REQUIRED ophanic`
  4. `pipx run --spec ophanic>=REQUIRED ophanic`

The vendored copy comes before uvx and pipx on purpose: it's local and
instant, while those two go to the network, and the PyPI release may be older
than this plugin and lack its commands. Hooks never use 3 or 4 (a hook must
answer in a second, not wait on a download).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

REQUIRED = (1, 2, 0)
PLUGIN_ROOT = Path(__file__).resolve().parent.parent
LIB = PLUGIN_ROOT / "lib"
NEED_PYTHON = "Ophanic's tools need Python: `pipx install ophanic`."


@dataclass
class Runner:
    kind: str                 # "path" | "vendored" | "uvx" | "pipx"
    argv: list[str]
    env: dict = field(default_factory=dict)

    def run(self, args: list[str], input: str | None = None, timeout: float | None = None,
            capture: bool = True) -> subprocess.CompletedProcess:
        env = dict(os.environ)
        env.update(self.env)
        return subprocess.run(self.argv + list(args), input=input, text=True, env=env, timeout=timeout,
                              capture_output=capture)


def _version(text: str) -> tuple[int, ...] | None:
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(int(x) for x in m.groups()) if m else None


def _cache_file() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "ophanic" / "resolver.json"


def _probe_path(exe: str, timeout: float = 3.0) -> bool:
    """Is this ophanic new enough? Cached by path and mtime."""
    try:
        mtime = os.stat(exe).st_mtime
    except OSError:
        return False
    key = f"{exe}:{mtime}"
    cache = _cache_file()
    try:
        known = json.loads(cache.read_text())
    except (OSError, ValueError):
        known = {}
    if key in known:
        return bool(known[key])
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=timeout)
        v = _version(out.stdout + out.stderr) if out.returncode == 0 else None
        ok = v is not None and v >= REQUIRED
    except (OSError, subprocess.SubprocessError):
        ok = False
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        known[key] = ok
        cache.write_text(json.dumps(known))
    except OSError:
        pass
    return ok


def candidates(fast: bool = False):
    spec = "ophanic>=" + ".".join(map(str, REQUIRED))
    exe = shutil.which("ophanic")
    if exe and Path(exe).resolve().parent != (PLUGIN_ROOT / "bin").resolve():
        yield "path", lambda: Runner("path", [exe]) if _probe_path(exe) else None
    if (LIB / "ophanic" / "__init__.py").is_file():
        yield "vendored", lambda: Runner("vendored", [sys.executable, "-m", "ophanic"],
                                         {"PYTHONPATH": str(LIB) + os.pathsep + os.environ.get("PYTHONPATH", "")})
    if fast:
        return
    if shutil.which("uvx"):
        yield "uvx", lambda: Runner("uvx", ["uvx", "--quiet", "--from", spec, "ophanic"])
    if shutil.which("pipx"):
        yield "pipx", lambda: Runner("pipx", ["pipx", "run", "--spec", spec, "ophanic"])


def resolve(fast: bool = False) -> Runner | None:
    for _kind, make in candidates(fast):
        r = make()
        if r is None:
            continue
        if r.kind in ("uvx", "pipx"):
            try:
                out = r.run(["--version"], timeout=120)
            except (OSError, subprocess.SubprocessError):
                continue
            v = _version(out.stdout)
            if out.returncode != 0 or v is None or v < REQUIRED:
                continue
        return r
    return None


def import_vendored():
    """Put the vendored package on sys.path (for in-process hooks)."""
    if (LIB / "ophanic" / "__init__.py").is_file() and str(LIB) not in sys.path:
        sys.path.insert(0, str(LIB))


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    r = resolve()
    if r is None:
        print(NEED_PYTHON)
        return 127
    try:
        return r.run(args, capture=False).returncode
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
