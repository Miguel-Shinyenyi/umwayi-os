"""G-0534 (owner, 2026-12-23): TEST MODE lifts the DAILY RATE counters only, so a test series is not stopped after a few runs.
One word, `UMWAYI_TEST_MODE`, exact value `1`, read in `on` and nowhere else. Only a manual run sets it: the option `--test-mode` of
`modal run deploy/modal_projects.py::once`. The scheduled loop and the deploy never set it, and the child environment of a slice is built
from nothing, so the word does not leak in from the Secret. Quality and safety rules are NOT touched: the fix try cap, the goal
creation rounds, the plan cap, the scope and guard rules, the never-panel table, the kill switch, the secrets rules and the usage-limit
marks stay as they are. The counts are still kept and printed, so the log shows real numbers."""
from __future__ import annotations

import os

ENV = "UMWAYI_TEST_MODE"
LIFTED = 10 ** 6  # the ceiling a lifted counter reports
NAMES = ("automatic starts a day (autocount HARD_PER_DAY)", "Boot starts a day (BOOT_STARTS_PER_DAY, BOOT_HARD_STOP_PER_DAY)",
         "main goal asks a day (MAX_ASKS_A_DAY)", "merge asks per pull request and day (MAX_MERGE_ASKS_PER_DAY)",
         "silent vote asks per head and day (SILENT_ASKS_PER_DAY)")
LINE = "TEST MODE: daily rate counters are lifted (" + "; ".join(NAMES) + "). Safety rules are unchanged."


def on(environ=None) -> bool:
    """True only when the word is exactly `1`. `environ` None reads the process environment."""
    env = os.environ if environ is None else environ
    try:
        return env.get(ENV) == "1"
    except AttributeError:
        return False


def ceiling(default: int, environ=None) -> int:
    """The ceiling of a daily rate counter: its own number, or LIFTED in test mode."""
    return LIFTED if on(environ) else default
