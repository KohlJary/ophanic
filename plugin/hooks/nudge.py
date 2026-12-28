"""Ophanic nudges: skills only help if the model reaches for them.

session: one standing line at startup, so the skills are in mind before the first ask.
prompt:  on any prompt that asks to build, add, change or fix something (gate.py), in a
         project with UI code: the component library, ranked by the prompt, built or
         refreshed on the spot when it's missing or stale (into a cache, not the repo), led
         by a heads-up about duplicates related to the prompt. The draw-first line only for a
         new view, page or panel, or a layout change; the lay-it-out line on structure problems.
post:    after a Write/Edit of a .tsx/.jsx file, if it defines a new component that looks
         like one the codebase already has, say so while it's still cheap to reuse.
pre:     before an Edit/Write of a source file the atlas maps, that file's blast radius
         (who reaches it, what it touches), once per file per session.
The atlas also speaks on prompts that say change/rename/refactor/remove (impact of the
symbols named) or cleanup/orphans, and adds one line at startup when it exists.
Silent otherwise. Never blocks; any error prints nothing.
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "bin"))
sys.path.insert(0, str(HERE))
import gate  # noqa: E402

SESSION = ("Ophanic is the default way to think about structure here, not an occasional tool. "
           "The rule: any time you have to keep track of how things relate hierarchically or spatially "
           "(plans, a system's parts, a codebase, a triage, people and how they relate, a schedule), lay it out "
           "as an Ophanic box drawing and work from it (skill lay-it-out); a flat list or a prose description "
           "of structure is the exception and needs a reason. For UI: before a new view, page or panel, or a "
           "layout change, draw it first (skill draw-first). Adding to or fixing an existing view doesn't need "
           "a drawing; reuse the components the codebase already has.")
DRAW = ("This is a new view or a layout change: draw it as an Ophanic layout first and agree on the drawing "
        "(skill draw-first; check layouts/ for an existing drawing).")
LAY_OUT = ("This is a structure problem: lay it out as an Ophanic box drawing before sorting "
           "or summarizing it, and read the shape back (skill lay-it-out).")
COMPONENT_FILE = (".tsx", ".jsx")
BUDGET = 4000   # characters of context one prompt adds, all of it together
MIN_LIB = 1200  # the library never gets less than this
SOURCE_FILE = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
CHANGE = re.compile(r"\b(chang\w*|renam\w*|refactor\w*|remov\w*|delet\w*|migrat\w*|rewrit\w*|replac\w*|"
                    r"modif\w*|split\w*|extract\w*|move|deprecat\w*|what uses|who uses|what calls|who calls|"
                    r"what breaks|will break|blast radius|impact)\b", re.I)
STRUCT_CLEAN = re.compile(r"\b(clean ?up|dead code|orphan\w*|unused|prune|cruft)\b", re.I)


def ophanic_hook(event: str, data: dict, timeout: float) -> str:
    """Run `ophanic hook <event>` through the resolver: in-process when it's the
    vendored copy, else the ophanic on PATH. '' on any failure, or no Ophanic."""
    try:
        import resolve
        if event in ("pre", "session", "atlas") and (resolve.LIB / "ophanic" / "atlas").is_dir():
            # the atlas ships with the plugin: in-process, whatever older ophanic is on PATH
            resolve.import_vendored()
            from ophanic.atlas import hooks as atlas_hooks
            return atlas_hooks.context(event, data)
        runner = resolve.resolve(fast=True)
        if runner is None:
            return ""
        if runner.kind == "vendored":
            resolve.import_vendored()
            from ophanic.library import auto
            if event in ("pre", "session", "atlas"):
                from ophanic.atlas import hooks as atlas_hooks
                return atlas_hooks.context(event, data)
            if event == "prompt":
                return auto.prompt_context(Path(data.get("cwd") or "."), data.get("session_id", ""),
                                          prompt=data.get("prompt") or "",
                                          cap=int(data.get("ophanic_cap") or auto.INJECT_CAP))
            fp = (data.get("tool_input") or {}).get("file_path")
            return auto.post_write_context(Path(fp)) if fp else ""
        out = runner.run(["hook", event], input=json.dumps(data), timeout=timeout)
        return out.stdout.strip() if out.returncode == 0 else ""
    except Exception:  # noqa: BLE001  silent: a hook never errors on every prompt
        return ""


def emit(event: str, text: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}))


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "prompt"
    if mode == "session":
        data = {}
        try:
            import select
            if not sys.stdin.isatty() and select.select([sys.stdin], [], [], 0.2)[0]:
                data = json.loads(sys.stdin.read() or "{}")
        except (ValueError, OSError):
            data = {}
        extra = ophanic_hook("session", data, timeout=2) if data.get("cwd") else ""
        emit("SessionStart", SESSION + ("\n" + extra if extra else ""))
        return
    data = json.load(sys.stdin)
    if mode == "pre":
        fp = (data.get("tool_input") or {}).get("file_path") or ""
        if not fp.endswith(SOURCE_FILE):
            return
        text = ophanic_hook("pre", data, timeout=2)
        if text:
            emit("PreToolUse", text)
        return
    if mode == "post":
        fp = (data.get("tool_input") or {}).get("file_path") or ""
        if not fp.endswith(COMPONENT_FILE):
            return
        text = ophanic_hook("post", data, timeout=2)
        if text:
            emit("PostToolUse", text)
        return
    prompt = data.get("prompt", "")
    # one injection per prompt, about BUDGET characters in all: the short lines
    # and the atlas first, then the library in whatever room is left
    hints = []
    if gate.draws(prompt):
        hints.append(DRAW)
    if gate.structure(prompt):
        hints.append(LAY_OUT)
    atlas = ophanic_hook("atlas", data, timeout=6) if (CHANGE.search(prompt) or STRUCT_CLEAN.search(prompt)) else ""
    if atlas:
        atlas = atlas if len(atlas) <= BUDGET // 2 else atlas[:BUDGET // 2].rsplit("\n", 1)[0] + "\n(…more: /ophanic:query)"
        hints.append(atlas)
    if gate.wants_code(prompt):
        room = BUDGET - sum(len(h) + 1 for h in hints)
        lib = ophanic_hook("prompt", dict(data, ophanic_cap=max(MIN_LIB, room)), timeout=6)  # '' with no UI code
        if lib:
            hints.insert(1 if hints and hints[0] == DRAW else 0, lib)
    if hints:
        emit("UserPromptSubmit", "\n".join(hints))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001  a nudge must never break a prompt
        pass
