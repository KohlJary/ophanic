"""Ophanic nudges: skills only help if the model reaches for them.

session: one standing line at startup, so the skills are in mind before the first ask.
prompt:  a targeted line only when the prompt smells like a layout or a structure problem.
         On a UI prompt in a project with UI code, also the component library: built or
         refreshed on the spot when it's missing or stale (into a cache, not the repo), led
         by a heads-up about components that look built more than once.
post:    after a Write/Edit of a .tsx/.jsx file, if it defines a new component that looks
         like one the codebase already has, say so while it's still cheap to reuse.
Silent otherwise. Never blocks; any error prints nothing.
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "bin"))

SESSION = ("Ophanic is the default way to think about structure here, not an occasional tool. "
           "The rule: any time you have to keep track of how things relate hierarchically or spatially, "
           "that's Ophanic. So whenever a task involves a UI, or more than a few related things (plans, a system's parts, a "
           "codebase, a triage, people and how they relate, a schedule), draw it as an Ophanic box layout "
           "first, check it parses, show it, and work from the drawing (skills draw-first and lay-it-out). "
           "A flat list or a prose description of structure is the exception and needs a reason.")

UI = re.compile(r"\b(layout|ui|ux|interface|screen|panel|sidebar|navbar|modal|component|frontend|front-end|"
                r"css|tailwind|responsive|mobile|mockup|mock-up|wireframe|dashboard|redesign)s?\b", re.I)
STRUCT = re.compile(r"\b(organi[sz]e|organi[sz]ation|sort|triage|clean ?up|orphan|map|roadmap|backlog|"
                    r"epics?|plans|architecture|structure|overview|inventory|how .{0,30} fit|"
                    r"big list|categor(y|ies)|group(ing)?)\b", re.I)
COMPONENT_FILE = (".tsx", ".jsx")


def ophanic_hook(event: str, data: dict, timeout: float) -> str:
    """Run `ophanic hook <event>` through the resolver: in-process when it's the
    vendored copy, else the ophanic on PATH. '' on any failure, or no Ophanic."""
    try:
        import resolve
        runner = resolve.resolve(fast=True)
        if runner is None:
            return ""
        if runner.kind == "vendored":
            resolve.import_vendored()
            from ophanic.library import auto
            if event == "prompt":
                return auto.prompt_context(Path(data.get("cwd") or "."), data.get("session_id", ""),
                                          prompt=data.get("prompt") or "")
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
        emit("SessionStart", SESSION)
        return
    data = json.load(sys.stdin)
    if mode == "post":
        fp = (data.get("tool_input") or {}).get("file_path") or ""
        if not fp.endswith(COMPONENT_FILE):
            return
        text = ophanic_hook("post", data, timeout=2)
        if text:
            emit("PostToolUse", text)
        return
    prompt = data.get("prompt", "")
    hints = []
    if UI.search(prompt):
        hints.append("This touches a UI: draw it as an Ophanic layout first and agree on the drawing "
                     "(skill draw-first; check layouts/ for an existing drawing).")
        lib = ophanic_hook("prompt", data, timeout=6)
        if lib:
            hints.append(lib)
    if STRUCT.search(prompt):
        hints.append("This is a structure problem: lay it out as an Ophanic box drawing before sorting "
                     "or summarizing it, and read the shape back (skill lay-it-out).")
    if hints:
        emit("UserPromptSubmit", "\n".join(hints))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001  a nudge must never break a prompt
        pass
