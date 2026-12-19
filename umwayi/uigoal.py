"""The acceptance list of a UI goal (G-0342).

A goal has no `kind` field, so a UI goal is marked the way a module row is: its task title or goal text starts with `UI:`
(`MARK`). The mark is data for the planner and the doc, nothing else changes. A UI goal carries one acceptance list: the
screens, the widths, the colour schemes, the lowest contrast ratio, and the two checks no tool can judge for us (labels and
tab order). The list is plain text of `key: value` lines, so a person reads it and a test checks it. Pure: no file, no program."""
from __future__ import annotations

MARK = "UI:"
WIDTHS = (360, 768, 1280)
SCHEMES = ("light", "dark")
MAX_SCREENS = 20
KEYS = ("screens", "widths", "schemes", "contrast", "labels", "tab_order")
BAD = "UI acceptance: %s"


def is_ui(text) -> bool:
    return isinstance(text, str) and text.lstrip().lower().startswith(MARK.lower())


def parse_acceptance(text) -> dict:
    """The list as a dict, or ValueError with a fixed message. Every key is needed once; no key outside KEYS."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError(BAD % "the list is empty")
    got = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        key, sep, value = line.partition(":")
        key, value = key.strip().lower(), value.strip()
        if not sep or key not in KEYS:
            raise ValueError(BAD % "a line is not one of the keys")
        if key in got:
            raise ValueError(BAD % "a key is given twice")
        got[key] = value
    for key in KEYS:
        if key not in got:
            raise ValueError(BAD % "a key is missing: " + key)
    screens = [s.strip() for s in got["screens"].split(",") if s.strip()]
    if not screens or len(screens) > MAX_SCREENS:
        raise ValueError(BAD % "screens needs 1 to %d names" % MAX_SCREENS)
    try:
        widths = [int(w) for w in got["widths"].replace(" ", "").split(",")]
    except ValueError:
        raise ValueError(BAD % "widths are whole numbers") from None
    if tuple(widths) != WIDTHS:
        raise ValueError(BAD % "widths must be 360, 768, 1280")
    schemes = [s.strip().lower() for s in got["schemes"].split(",")]
    if sorted(schemes) != sorted(SCHEMES):
        raise ValueError(BAD % "schemes must be light and dark")
    try:
        contrast = float(got["contrast"])
    except ValueError:
        raise ValueError(BAD % "contrast is a number") from None
    if not 3.0 <= contrast <= 21.0:
        raise ValueError(BAD % "contrast is from 3 to 21")
    for key in ("labels", "tab_order"):
        if got[key].lower() not in ("required", "checked"):
            raise ValueError(BAD % key + " is required or checked")
    return {"screens": screens, "widths": widths, "schemes": schemes, "contrast": contrast,
            "labels": got["labels"].lower(), "tab_order": got["tab_order"].lower()}


def render_acceptance(data: dict) -> str:
    """The text of a list, in the order of KEYS. Parses back to the same dict."""
    return "\n".join([
        "screens: " + ", ".join(data["screens"]),
        "widths: " + ", ".join(str(w) for w in data["widths"]),
        "schemes: " + ", ".join(data["schemes"]),
        "contrast: %s" % data["contrast"],
        "labels: " + data["labels"],
        "tab_order: " + data["tab_order"],
    ]) + "\n"
