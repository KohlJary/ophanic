"""Ophanic nudges: skills only help if the model reaches for them.

session: one standing line at startup, so the skills are in mind before the first ask.
prompt:  a targeted line only when the prompt smells like a layout or a structure problem.
Silent otherwise. Never blocks; any error prints nothing.
"""
import json
import re
import sys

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


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "prompt"
    if mode == "session":
        out = {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": SESSION}}
        print(json.dumps(out))
        return
    prompt = json.load(sys.stdin).get("prompt", "")
    hints = []
    if UI.search(prompt):
        hints.append("This touches a UI: draw it as an Ophanic layout first and agree on the drawing "
                     "(skill draw-first; check layouts/ for an existing drawing).")
    if STRUCT.search(prompt):
        hints.append("This is a structure problem: lay it out as an Ophanic box drawing before sorting "
                     "or summarizing it, and read the shape back (skill lay-it-out).")
    if hints:
        out = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                      "additionalContext": " ".join(hints)}}
        print(json.dumps(out))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001  a nudge must never break a prompt
        pass
