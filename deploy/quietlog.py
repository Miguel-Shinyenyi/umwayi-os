"""Q-1826 (E49-20): a line that says the same thing again is printed once.

e2e49 printed `goal G-M0083 task T-01 is stopped (unanswered), so goal G-M0083 is halted` 27 times for 15 goals, the handled digest 8 times
with the same text, 15 goal budget lines and 6 `Blame trace` lines, one for each slice. They hid the lines that changed.

`Quiet` remembers the last text printed for each key (a rule name plus the id the line is about). A line whose text is the same as the last one
of its key is left out and counted. A line of another text for the same key prints, so a change is never hidden. `summary()` gives one line that
names how many repeats were left out, once for a slice, and clears the count. A line that matches no rule always prints. Pure: no output of its
own, no clock."""
from __future__ import annotations

import re

_TAIL = re.compile(r"\s*\[UU slice[^\]]*\]\s*$")  # the per slice money tail of a loop line changes every slice and is not the news

# (rule name, a pattern whose first group is the id the line is about). First match wins.
RULES = (
    ("halted", re.compile(r"Loop: goal (G-\w+) task \S+ is stopped \(unanswered\), so goal \S+ is halted")),
    ("digest", re.compile(r"(Handled by the panel \(shadow mode, no user\))")),
    ("budget", re.compile(r"Goal (G-\w+ task \S+): the goal budget (?:is spent|has )")),
    ("blame", re.compile(r"Blame trace: .*?this run (\S+)")),
)


_HEAD = re.compile(r"^(?:\[[^\]\n]*\] )?(?:[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z )?(?:\[[^\]\n]*\] )?")  # the tag and the time of a relayed line


def _norm(line: str) -> str:
    return _TAIL.sub("", _HEAD.sub("", str(line).strip(), count=1)).strip()


class Quiet:
    def __init__(self, rules=RULES):
        self.rules, self.last, self.left_out = rules, {}, {}

    def key_of(self, line):
        """(rule name, id) of a line that a rule covers, else None."""
        text = str(line)
        for name, pat in self.rules:
            m = pat.search(text)
            if m:
                return name, m.group(1)
        return None

    def show(self, line) -> bool:
        """True when the line is printed: it is not covered by a rule, or its text differs from the last one printed for its key."""
        key = self.key_of(line)
        if key is None:
            return True
        text = _norm(line)
        if self.last.get(key) == text:
            self.left_out[key[0]] = self.left_out.get(key[0], 0) + 1
            return False
        self.last[key] = text
        return True

    def summary(self) -> str:
        """One line for the repeats left out since the last call, or an empty text. It clears the count."""
        if not self.left_out:
            return ""
        words = ", ".join(f"{n} {name}" for name, n in sorted(self.left_out.items()))
        self.left_out = {}
        return f"Log: {words} repeated line(s) with no change were left out."
