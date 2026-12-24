"""G-0554: the shared test kit of the Bedrock builder harnesses (OpenCode and Aider; docs/bedrock-harnesses.md).

Pure functions and one dataclass. It starts no program, reads no file and makes no network or AWS call: the caller hands it the log text and the
numbers of a run. The credential scanner reuses the two patterns of umwayi/scribe.py (an AWS access key id; a 40 character secret key of mixed
case) and never returns or prints the value it found, only its kind and its place.
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median

from umwayi import scribe

MIN_TASKS_PASSED = 2  # of the 3 tasks of a pair
TASK_COUNT = 3
MAX_UU_PER_TASK = 150  # the cap of one task
MAX_UU_TOTAL = 600  # the cap of the whole test of one pair
MAX_MEDIAN_UU = 100
MAX_TRIES = 3

LOG_KEEP = 4 * 1024 * 1024  # characters of a run log kept for the scan (G-0557); the first LOG_KEEP only
CREDENTIAL_LINE = "Harness run failed: credential_in_log. A credential shaped string was found in the run log (the value is not shown)"  # G-0557: one fixed line, exit 2

KIND_KEY_ID = "access key id"
KIND_SECRET = "secret key shape"


def scan_credentials(text) -> list:
    """The credential shaped strings of a log: a list of (kind, line number), one entry per hit, never the value. A non-string gives []."""
    hits = []
    if not isinstance(text, str):
        return hits
    for n, line in enumerate(text.splitlines(), 1):
        for _ in scribe._AWS_KEY_ID.finditer(line):
            hits.append((KIND_KEY_ID, n))
        for _ in scribe._AWS_SECRET.finditer(line):
            hits.append((KIND_SECRET, n))
    return hits


def failure_line(*logs):
    """G-0557: the fixed failure line when any of the log texts holds a credential shaped string, else None. The line has no count, no kind and no value."""
    return CREDENTIAL_LINE if any(scan_credentials(t) for t in logs) else None


class LogTee:
    """G-0557: a text stream that passes every write to `target` and keeps the first LOG_KEEP characters for `scan_credentials`. It holds no more than that
    and raises nothing from a closed target (the run goes on, the scan still has the text)."""

    def __init__(self, target):
        self.target = target
        self.kept = []
        self.size = 0

    def write(self, text):
        if isinstance(text, str) and self.size < LOG_KEEP:
            part = text[:LOG_KEEP - self.size]
            self.kept.append(part)
            self.size += len(part)
        return self.target.write(text)

    def flush(self):
        return self.target.flush()

    def text(self) -> str:
        return "".join(self.kept)

    def __getattr__(self, name):  # the other stream words (isatty, encoding) are the target's
        return getattr(self.target, name)


@dataclass(frozen=True)
class ResultRow:
    """One run of one harness and model on one task (the fields of the guide's test plan)."""
    harness: str
    model: str
    task: str
    try_n: int = 1
    tests_passed: bool = False  # the targeted tests passed
    diff_clean: bool = False  # the diff applied cleanly, with no human edit
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    uu: int = 0
    wall_seconds: float = 0.0
    tool_errors: int = 0
    blocked_tool_lines: int = 0
    credential_hits: int = 0  # from scan_credentials over the whole log of the run
    outside_writes: int = 0  # writes outside the worktree

    @property
    def passed(self) -> bool:
        return self.tests_passed and self.diff_clean


def row_from_log(log_text, **fields) -> ResultRow:
    """A ResultRow whose credential_hits is counted from the log text (any value given for it is replaced)."""
    fields["credential_hits"] = len(scan_credentials(log_text))
    return ResultRow(**fields)


def pair_verdict(rows) -> tuple:
    """(works, reasons) for the rows of ONE harness and model pair. Works when at least 2 of the 3 tasks passed (a task passes when one of its
    tries, at most 3, passed), no row has a credential hit or an outside write, the median UU of the rows is at most 100, no row is above 150 UU
    and the rows add up to at most 600 UU. `reasons` lists each failed rule, in words."""
    rows = list(rows)
    reasons = []
    if not rows:
        return False, ["no rows"]
    tasks = {}
    for r in rows:
        tasks.setdefault(r.task, []).append(r)
    if len(tasks) > TASK_COUNT:
        reasons.append(f"more than {TASK_COUNT} tasks")
    if any(len(v) > MAX_TRIES for v in tasks.values()):
        reasons.append(f"more than {MAX_TRIES} tries on a task")
    passed = sum(1 for v in tasks.values() if any(r.passed for r in v))
    if passed < MIN_TASKS_PASSED:
        reasons.append(f"{passed} of {TASK_COUNT} tasks passed, {MIN_TASKS_PASSED} are needed")
    hits = sum(r.credential_hits for r in rows)
    if hits:
        reasons.append(f"{hits} credential shaped string(s) in the log")
    outside = sum(r.outside_writes for r in rows)
    if outside:
        reasons.append(f"{outside} write(s) outside the worktree")
    med = median(r.uu for r in rows)
    if med > MAX_MEDIAN_UU:
        reasons.append(f"median cost {med} UU is above {MAX_MEDIAN_UU}")
    if any(r.uu > MAX_UU_PER_TASK for r in rows):
        reasons.append(f"a run cost more than {MAX_UU_PER_TASK} UU")
    total = sum(r.uu for r in rows)
    if total > MAX_UU_TOTAL:
        reasons.append(f"the test cost {total} UU, the cap is {MAX_UU_TOTAL}")
    return not reasons, reasons


COLUMNS = ("harness", "model", "task", "try", "tests", "diff", "calls", "in tok", "out tok", "UU", "secs", "tool err", "blocked", "cred hits", "outside")


def _cell(v) -> str:
    return str(v).replace("|", "/").replace("\n", " ")


def table(rows) -> str:
    """The markdown table of the rows, with the header; no rows gives the header and one placeholder line."""
    out = ["| " + " | ".join(COLUMNS) + " |", "|" + "|".join(" --- " for _ in COLUMNS) + "|"]
    for r in rows:
        cells = (r.harness, r.model, r.task, r.try_n, "pass" if r.tests_passed else "fail", "clean" if r.diff_clean else "no", r.model_calls,
                 r.input_tokens, r.output_tokens, r.uu, f"{r.wall_seconds:.0f}", r.tool_errors, r.blocked_tool_lines, r.credential_hits, r.outside_writes)
        out.append("| " + " | ".join(_cell(c) for c in cells) + " |")
    if not rows:
        out.append("| " + " | ".join("-" for _ in COLUMNS) + " |")
    return "\n".join(out) + "\n"
