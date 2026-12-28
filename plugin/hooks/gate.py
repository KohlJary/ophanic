"""Which prompts get what, for the plugin's prompt hook. Pure standard library.

wants_code(prompt): the prompt asks to build, add, change or fix something.
    In a project with components, the library goes in on these. It used to
    take a UI keyword list, and real tickets missed it ("tab", "view",
    "dialog", "page" weren't on it; bet #316 found 0 of 10 matched without a
    "Labels: frontend" line). Now the test is the ask, not the vocabulary:
    a sentence or bullet that starts with a doing verb, or says something is
    wanted or broken, or ticket furniture ("Done when:"). Filtered only by the
    obvious non-code prompts: git chores, explain/describe/what/why questions,
    "don't change anything", thanks and chatter.
draws(prompt): a new view, page or panel, or a change to a layout. Only these
    get the draw-first nudge; adding to an existing view doesn't.
structure(prompt): a structure problem (lay-it-out). Unchanged from 1.5.
"""
from __future__ import annotations

import re

_ACTION = (r"build|add|implement|create|make|change|update|fix|refactor|rename|move|remove|delete|drop|wire|"
           r"hook up|support|show|display|hide|put|give|let|allow|integrate|replace|rewrite|redesign|restyle|"
           r"style|tweak|adjust|improve|extend|migrate|port|convert|split|extract|clean up|cleanup|polish|"
           r"swap|turn|enable|disable|introduce|finish|handle|render|prevent|stop|debug|patch|upgrade|"
           r"debounce|throttle|cache|validate|sort|filter|highlight|link|use|set up|setup|write|edit|rework|"
           r"redo|ship|limit|reject|retry|deprecate|delete|tidy|sort out|wrap|include|bring|merge \w+ into")
# a sentence that starts with one (after "please", "can you", "let's", "we need to", ...)
_LEAD = (r"(?:(?:please|pls|ok(?:ay)?|so|also|now|then|and|next|first|just|quickly|go ahead and|"
         r"can you|could you|would you|can we|could we|let's|lets|let us|we need to|we should|you should|"
         r"i need you to|i want you to|i'd like you to|i'd like to|help me|time to|try to)[\s,]+)*")
_DO = re.compile(rf"^\s*(?:[-*•]|\d+[.)])?\s*{_LEAD}(?:{_ACTION})\b", re.I)
# says something is wanted, or broken: ticket voice without an imperative
_WANT = re.compile(
    r"\b(should(?! I\b)|needs? (?:to|a|an)\b|we need\b|want(?:s)? (?:a|an|the|to|it|them|their|our|more)\b|"
    r"would like\b|keep asking for|there's no way|no way to|can't tell|can't|cannot|doesn't|does not|"
    r"isn't|is not|won't|never (?:clears|loads|shows|updates|works)|broken|is wrong|are wrong|bug\b|"
    r"regression|crash(?:es|ing)?\b|fails?\b|unreadable|flicker|hammers|returns? (?:a )?\d{3}|"
    r"pls\b|please\b)", re.I)
_TICKET = re.compile(r"^\s*(done when|acceptance criteria|repro|steps to reproduce|expected|actual)\s*:", re.I | re.M)

# obvious non-code: these alone never count
_GIT = re.compile(
    r"\b(git|commit|commits|push|pull|rebase|stash|pop|squash|amend|fetch|clone|cherry-pick|tag|branch|branches|pr|pull request|merge (?:the|this|it|"
    r"that|main|master)|diff|log|blame|status|checkout|reset|revert)\b", re.I)
_ASK = re.compile(
    r"^\s*(what|what's|whats|why|who|whom|whose|where|when|which|how|is|are|was|were|do|does|did|has|have|"
    r"explain|describe|summari[sz]e|tell me|walk me through|show me|list|find|count|check|review|read|look at|"
    r"remind me|can you (?:explain|describe|summari[sz]e|tell|check|look|show|list|find|walk)|"
    r"could you (?:explain|describe|summari[sz]e|tell|check|look|show|list|find|walk))\b", re.I)
_HANDS_OFF = re.compile(
    r"\b(don't|do not|without) (?:change|changing|edit|editing|touch|touching|modify|modifying|write|writing)\b|"
    r"\bjust (?:explain|tell me|answer|look|read|show me)\b|\bno code\b|\b(?:stay|keep (?:it|this)|be|work|treat (?:it|this) as|in) read-only\b|\bread-only (?:mode|session|pass|review)\b|\bresolve nothing\b", re.I)


def _sentences(prompt: str) -> list[str]:
    out = []
    for line in prompt.splitlines():
        # clauses too: "Message edits: show ...", "On the invite dialog, add ..."
        out += [s for s in re.split(r"(?<=[.!?])\s+|;\s+|:\s+|,\s+", line) if s.strip()]
    return out


_GIT_VERB = re.compile(rf"^\s*{_LEAD}(?:git|commit|push|pull|rebase|stash|squash|amend|tag|fetch|clone|"
                       r"cherry-pick|checkout|force-push|open a pr|open a pull request|create a branch)\b", re.I)


def _git_only(s: str) -> bool:
    """A sentence about git, not code (commit this, open a PR, squash the last three)."""
    if _GIT_VERB.search(s):
        return True
    if not _GIT.search(s):
        return False
    rest = _GIT.sub(" ", s)
    rest = re.sub(r"\b(open|create|make|add|write|put|update|push|it|this|that|the|a|an|and|then|again|onto|on|"
                  r"to|for|against|with|short|description|message|main|master|origin|branch|v?\d[\w.]*|"
                  r"please|pls|can|you|now|up|new)\b", " ", rest, flags=re.I)
    return not re.search(r"[a-z]{3,}", rest, re.I)


_CHATTER = re.compile(
    r"^\s*(?:thanks?|thank you|ty|ok(?:ay)?|k|cool|nice|great|lol|lmao|ha+|yes|yep|yeah|no|nope|sure|perfect|"
    r"awesome|looks good|lgtm|got it|sounds good|good|done|hm+|wait|hello|hi|hey|right|interesting|word|"
    r"bet|sweet|wow|oh|ah)\b[\s\w,!.']{0,25}$", re.I)


def wants_code(prompt: str) -> bool:
    """In a project with components, anything that isn't plainly not a code ask.
    The non-code prompts are the small, recognizable class (questions, git
    chores, hands-off requests, chatter), so they're what gets matched."""
    text = (prompt or "").strip()
    if not text or _HANDS_OFF.search(text) or _CHATTER.search(text):
        return False
    if _TICKET.search(text):
        return True
    sentences = [s for s in _sentences(text) if not _git_only(s) and not _CHATTER.search(s)]
    if not sentences:
        return False
    if len(text.split()) < 4 and not any(_DO.search(s) for s in sentences):
        return False  # "go on", "and the other one": a continuation, not a new ask
    first = sentences[0]
    if _DO.search(first) and not _ASK.search(first):
        return True
    if _ASK.search(first) or first.rstrip().endswith("?"):
        # a question; it's an ask only if a later sentence tells us to do something
        return any(_DO.search(s) and not _ASK.search(s) for s in sentences[1:])
    return True  # a statement in a code project: ticket voice ("There's no loading state ...")


# ---- draw-first: new views, pages, panels; layout changes ---------------------------

_SURFACE = (r"page|pages|screen|screens|view|views|panel|panels|dashboard|dashboards|sidebar|sidebars|rail|"
            r"area|center|centre|hub|section|wizard|flow|route|layout|landing|home ?page|portal|console|drawer|workspace")
_NEW = re.compile(
    rf"\b(?:new|add(?:ing)?|build(?:ing)?|create|creating|design|make|start(?:ing)?|introduce|want|need|"
    rf"asking for)\b(?:\s+(?:a|an|the|our|its|their|one|another|separate|public|full|dedicated|whole|own|"
    rf"\w+(?:-\w+)?)){{0,4}}\s+(?:{_SURFACE})\b", re.I)
_LAYOUT = re.compile(
    r"\b(layout|re-?arrange|reorgani[sz]e|rework the (?:\w+ )?(?:screen|page|view|layout)|redesign|wireframe|"
    r"mock-?up|responsive|on mobile and|on desktop and|stacked on mobile|left rail|right sidebar|"
    r"collapsible (?:left|right)? ?(?:sidebar|panel|rail)|full width|(?:two|three|four|2|3|4)[- ]columns?|"
    r"grid of|split view|side by side|"
    r"move (?:the )?[\w ]{1,30} (?:into|to) (?:a|the) (?:\w+ )?(?:sidebar|panel|rail|column|header|top bar|"
    r"left|right|bottom|top))\b", re.I)


def draws(prompt: str) -> bool:
    text = prompt or ""
    if not wants_code(text):
        return False
    return bool(_NEW.search(text) or _LAYOUT.search(text))


STRUCT = re.compile(r"\b(organi[sz]e|organi[sz]ation|sort|triage|clean ?up|orphan|map|roadmap|backlog|"
                    r"epics?|plans|architecture|structure|overview|inventory|how .{0,30} fit|"
                    r"big list|categor(y|ies)|group(ing)?)\b", re.I)


def structure(prompt: str) -> bool:
    return bool(STRUCT.search(prompt or ""))
