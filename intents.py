"""Only whole, unambiguous phrases are eligible for local execution."""

import re

APPS = {
    "calculator": "calculator",
    "calc": "calculator",
    "notepad": "notepad",
    "note pad": "notepad",
    "vs code": "vs code",
    "vscode": "vs code",
    "v s code": "vs code",
    "visual studio code": "vs code",
    "claude": "claude",
    "claude desktop": "claude",
}

SHORTCUTS = {
    "scroll down": ("page down", "go down a page", "scroll the page down", "scroll down one page"),
    "scroll up": ("page up", "go up a page", "scroll the page up", "scroll up one page"),
    "previous tab": (
        "go to the previous tab",
        "switch to previous tab",
        "switch to the previous tab",
        "go back one tab",
    ),
    "next tab": (
        "go to the next tab",
        "switch to next tab",
        "switch to the next tab",
        "go forward one tab",
    ),
    "go back": ("navigate back", "go back one page"),
    "go forward": ("navigate forward", "go forward one page"),
    "press escape": ("press esc", "hit escape"),
    "press tab": ("hit tab", "press the tab key"),
    "read screen": (
        "read the screen",
        "read my screen",
        "read this screen",
        "read what is on my screen",
    ),
    "zoom in": (
        "make this page bigger",
        "make the text bigger",
        "enlarge the page",
        "increase the zoom",
        "zoom in once",
    ),
    "zoom out": (
        "make this page smaller",
        "make the text smaller",
        "shrink the page",
        "decrease the zoom",
        "zoom out once",
    ),
}
LOOKUP = {phrase: action for action, phrases in SHORTCUTS.items() for phrase in (action, *phrases)}
PREFIX = re.compile(r"^(?:(?:hey )?orbit )?(?:(?:can|could|would) you )?(?:please )?")
LAUNCH = re.compile(
    r"(?:open|launch|start|bring up|run|pull up) (?:the |my )?(?:windows )?(.+?)(?: app)?"
)


def resolve(command):
    raw = command.lower()
    # Never strip a word from a dictation payload or expand a confirmation.
    if raw.startswith(("type ", "write ", "click ", "point at ")):
        return raw
    phrase = " ".join(raw.rstrip(".!?").replace(",", " ").split())
    phrase = PREFIX.sub("", phrase).removesuffix(" please").removesuffix(" for me")
    match = LAUNCH.fullmatch(phrase)
    if match and match[1] in APPS:
        return "open " + APPS[match[1]]
    return LOOKUP.get(phrase, raw)
