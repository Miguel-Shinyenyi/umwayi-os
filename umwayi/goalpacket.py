"""Goal orchestration (W9.2): the task packet, the plan parser, the protected list, the scope check, the state table,
the roles rule and the strict readers of the helpers' result lines.

Pure: this module imports only `json`, `re`, `hashlib`, `dataclasses` and `posixpath`. It reads no file, no clock and
starts no process. Nothing here starts an AI helper (W9.R1, W9.R7). Text in a packet is data: it is never a path, a
command line or a URL to umwayi (W9.R4.2).

Errors name a fixed word and a packet number and never quote the text that was refused (W9.R5.3).
"""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
from dataclasses import dataclass

MAX_PLAN_BYTES = 32 * 1024
MAX_DEPTH = 4
MAX_TASKS = 8
MAX_TOTAL_MINUTES = 480
MIN_SIZE, MAX_SIZE = 15, 90
MAX_CONTEXT_FILES, MAX_CONTEXT_BYTES = 12, 200 * 1024
MAX_CHECKS, MAX_FILES = 8, 20
TEXT_MIN, TEXT_MAX = 10, 200
MAX_RESULT_BYTES = 8192
MAX_CHECK_BYTES = 4096
EVIDENCE_MIN, EVIDENCE_MAX = 5, 300

EFFORTS = ("low", "medium", "high", "xhigh", "max")
_MODEL = re.compile(r"^[A-Za-z0-9._:/-]{1,64}$")
_NAME = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
_GOAL_ID = re.compile(r"^G-[A-Z]?\d{4,}$")
_TASK_ID = re.compile(r"^T-\d{2}$")
_NONCE = re.compile(r"^[0-9a-f]{16}$")
_SECOND_SENTENCE = re.compile(r"[.!?]\s+\S")

# W9.R4.5: a fixed list. A trailing slash means the folder and everything under it.
PROTECTED = (
    "rules.yaml", "autonomy.yaml", "agents.yaml", "units.yaml", "umwayi.json", "schedule.yaml", "jobs.yaml",
    "workflows/", "LOGBOOK.md", "queue.md", ".umwayi/", ".kiro/steering/", ".github/",
    "docs/status-log.md", "docs/KNOWN-LIMITS.md", ".gitignore", "docs-parts/",
    "adapters/claude_code/rules.example.yaml", "adapters/kiro/rules.example.yaml",
    "adapters/stdio/rules.example.yaml", "adapters/opencode/rules.example.yaml",
)

# ----------------------------------------------------------------------------------------------- the states

STATES = ("queued", "running", "in review", "needs owner", "merged", "failed", "stopped")
TRANSITIONS = {
    "queued": ("running", "needs owner", "stopped"),
    "running": ("in review", "failed", "needs owner", "stopped", "queued"),  # queued: G-0256, a lost task goes on
    "in review": ("merged", "queued"),  # queued: G-0569, the gate stopped at this task or a restack met a conflict
    "needs owner": ("queued", "stopped", "merged"),  # merged: its own pull request was merged while it waited (Q-0446)
    "merged": (),
    "failed": ("merged",),  # merged: its own pull request was merged after the task failed (Q-0592)
    "stopped": (),
}
REASONS = {
    "queued": ("approved", "answered", "resumed", "root_current", "gate_conflict", "gate_failed", "restack_conflict"),
    "running": ("start",),
    "in review": ("checked",),
    "merged": ("observed", "declared"),
    "failed": ("builder", "outcome", "scope", "tests", "rejected", "stalled", "looping", "budget", "timeout", "readonly",
               "tester", "check", "empty"),
    "stopped": ("kill", "owner", "log", "signal", "unanswered", "supervisor"),
    "needs owner": ("ask", "unclear", "busy", "dirty", "leftover", "stale", "config", "fix_cap", "pr_closed"),
}

# One cause, one (state, reason). `reason_for` is the only function that chooses a reason word (W9.R6.2).
CAUSES = {
    # failed
    "agent_exit_nonzero": ("failed", "builder"),
    "agent_exit_2": ("failed", "builder"),
    # G-0711b (E38-20): the helper ended with exit 2 because umwayi's own logbook could not be written (`refusalnote.exit_word` says `log_fault`): not the builder's fault
    "log_fault": ("failed", "builder"),
    # G-0719e (E47-01): a check's own output says the machine had no usable temporary directory: the environment, not the work (a free restart)
    "check_env_tmp": ("failed", "tests"),
    # F2 of G-0012: a tester or check that exits with a code that is not 0 is named, not reported as the builder
    "tester_exit_2": ("failed", "tester"),
    "tester_exit_nonzero": ("failed", "tester"),
    # G-0690i (guide row G-0396 ask 2): a tester answer that parses as one object but has no `checks` key (or an empty list) when the task
    # has checks to run: a counted failed try (tester), bounded by the fix cap; never a pass and never a wait for a person
    "tester_no_checks": ("failed", "tester"),
    "check_exit_2": ("failed", "check"),
    "check_exit_nonzero": ("failed", "check"),
    "no_commit": ("failed", "outcome"),
    # G-0703b (Q-1443): the Bedrock proxy refused the request body of a run (over its limit, or no length); a counted failed try, not a no_commit
    "proxy_body": ("failed", "outcome"),
    "tree_not_clean": ("failed", "outcome"),
    "status_file_missing": ("failed", "outcome"),
    "status_file_invalid": ("failed", "outcome"),
    "limits_file_invalid": ("failed", "outcome"),
    # G-0688b: the builder's story was refused (no analogy, or under 100 words); not a broken file, so its own word
    "story_no_analogy": ("failed", "outcome"),
    # G-0689b (Q-1374): the builder report names no stored research id although research was stored for the topic: a counted failed try
    "no_research_source": ("failed", "outcome"),
    # Seen live on 2026-12-14 (G-0193 T-02): a builder changed none of the task's files, a file the task had to make
    # was not there, and the run still paid for a tester and three fix tries that could not pass. The scope check ends
    # such a build at once, and the next try has the rights of a first build (goalrun.FixRun.scope_check).
    "nothing_built": ("failed", "empty"),
    # G-M0110: a build changed no file of the task and every listed file is already there: ended before the tester
    "already_done": ("failed", "empty"),
    # G-0710a (E38-03): a builder said the task is already satisfied, but a tester or check failed it last: a counted failed try, never a free restart
    "already_done_untrusted": ("failed", "outcome"),
    "file_outside_packet": ("failed", "scope"),
    "protected_file_changed": ("failed", "scope"),
    "check_failed": ("failed", "tests"),
    # G-0714a (owner order 2026-12-27): a test nearest the change passes on the base and fails on the branch; a counted failed try, the names go to the next try
    "nearby_tests": ("failed", "tests"),
    "guide_rejected": ("failed", "rejected"),
    "no_progress": ("failed", "stalled"),
    "same_error_twice": ("failed", "looping"),
    "task_budget_spent": ("failed", "budget"),
    "agent_timeout": ("failed", "timeout"),
    "readonly_role_changed_tree": ("failed", "readonly"),
    # G-0036: a fix try whose diff touched a test, workflow, rules, budget or guard file (docs/goal-fix-loop-design.md)
    "fix_scope": ("failed", "scope"),
    # G-0036: a fix try of a task whose record holds no valid branch to work on
    "no_branch": ("failed", "outcome"),
    # stopped
    "kill_switch": ("stopped", "kill"),
    "owner_stop": ("stopped", "owner"),
    "owner_answered_no": ("stopped", "owner"),
    "rules_said_no": ("stopped", "owner"),
    "log_write_failed": ("stopped", "log"),
    "signal_received": ("stopped", "signal"),
    "deadline_passed": ("stopped", "unanswered"),
    "supervisor_lost": ("stopped", "supervisor"),
    # G-0256: a task whose supervisor ended goes back to `queued` and goes on from its kept work (goalstate.mark_lost)
    "supervisor_resumed": ("queued", "resumed"),
    # G-0563: a task that started beside another one changed files outside its plan: it goes back to queued, to run in series
    "undeclared_files": ("queued", "resumed"),
    # G-0703b (Q-1434): shadow mode, the cap of eight worktrees: the task stays queued for the next slice (no needs owner)
    "worktree_cap_wait": ("queued", "resumed"),
    # needs owner
    "rules_said_ask": ("needs owner", "ask"),
    "budget_said_ask": ("needs owner", "ask"),
    "agent_exit_3": ("needs owner", "ask"),
    "tool_blocked_by_rule": ("needs owner", "ask"),  # W56: the rules gate said No or Ask me first to a builder's call
    "result_unparsed": ("needs owner", "unclear"),
    "result_incomplete": ("needs owner", "unclear"),
    "packet_changed": ("needs owner", "unclear"),
    "tip_moved": ("needs owner", "unclear"),
    "check_unclear": ("needs owner", "unclear"),
    "guide_unclear": ("needs owner", "unclear"),
    "run_lock_busy": ("needs owner", "busy"),
    "worktree_not_clean": ("needs owner", "dirty"),
    "worktree_leftover": ("needs owner", "leftover"),
    "broker_lost": ("needs owner", "unclear"),  # W78 step 5: the enforcement broker ended before the helper's run did
    "provenance_not_recorded": ("needs owner", "config"),  # W49: the owner turned records on and one could not be made
    "unchecked_tool_call": ("needs owner", "unclear"),  # W78 step 8 (W41 C2): a tool call the platform reported and no hook checked
    "guard_file_changed": ("needs owner", "unclear"),  # W78 step 3 (W41 C1): a watched file changed during a run (Q5: stop)
    "worktree_cap": ("needs owner", "leftover"),
    # M0128: `goalstate.repair` found a task file ahead of the logbook and parked the task; the wait names why (a fixed reason word, as a status condition does)
    "file_ahead_of_logbook": ("needs owner", "unclear"),
    "main_behind_origin": ("needs owner", "stale"),
    "agent_cannot_be_gated": ("needs owner", "config"),
    "worktree_not_made": ("needs owner", "config"),
    "agent_exit_64": ("needs owner", "config"),
    # G-0626: a route CLI exited 0 with no commit and said it was denied the write (no allow flag in its argv): the owner decides the flag
    "helper_denied": ("needs owner", "config"),
    "fix_cap": ("needs owner", "fix_cap"),  # G-0033: the third failed fix try of a task (docs/goal-fix-loop-design.md)
    "pull_request_closed": ("needs owner", "pr_closed"),  # Q-0646: the task's pull request was closed without a merge
    # the other moves
    "owner_answered_yes": ("queued", "answered"),
    # Auto-7: the loop requeues a stale task itself once the root is current again
    "root_now_current": ("queued", "root_current"),
    "plan_approved": ("queued", "approved"),
    "child_started": ("running", "start"),
    "checked_all": ("in review", "checked"),
    "merge_observed": ("merged", "observed"),
    "merge_declared": ("merged", "declared"),
}


# G-0626: the words a helper CLI prints when it was refused a write or a shell call in a mode with no one to approve (Copilot -p:
# "I couldn't edit or commit a.txt: both the patch and shell write were denied because interactive approval isn't available.").
# One list for every route CLI. Matched on lower case text with the curly apostrophe made plain.
DENIAL_PHRASES = ("denied", "not permitted", "approval is not available", "approval isn't available", "approval is unavailable",
                  "interactive approval", "permission denied", "not allowed to")
HELPER_DENIED_TEXT = "the CLI was not allowed to write: it needs an allow flag (owner decision)"


# G-0717y (E44-09, e2e44: `the CLI was not allowed to write: it needs an allow flag` named no flag): the write words that `routeplatform.argv` gives each route CLI for a builder.
# A platform in this table is already started with its flag, so the line says so and names the denial line that matched; a missing flag is then not the cause.
WRITE_FLAGS = {"codex": "-s workspace-write", "copilot": "--allow-tool=write --allow-tool=shell", "droid": "--auto medium", "vibe": "--auto-approve",
               "agy": "--mode auto", "antigravity": "--mode auto", "cursor": "--force", "gemini": "--approval-mode yolo", "grok": "--always-approve",
               "hermes": "--yolo", "kimi": "--yolo"}


def denial_line(lines):
    """The first line of `lines` that holds a word of DENIAL_PHRASES, printable and cut at 160 characters, or None. Pure."""
    for line in lines or ():
        text = str(line).replace("\u2019", "'")
        if any(p in text.lower() for p in DENIAL_PHRASES):
            return "".join(c if c.isprintable() else " " for c in text.strip())[:160]
    return None


def denied_text(platform, matched=None) -> str:
    """HELPER_DENIED_TEXT with the exact flag of the platform and the line that matched: `... (codex is started with `-s workspace-write`, so the flag is
    given; the line that matched: ...)`. A platform with no entry says only the text. Pure."""
    flag = WRITE_FLAGS.get(platform) if isinstance(platform, str) else None
    out = HELPER_DENIED_TEXT
    if flag:
        out += f" (umwayi starts {platform} with `{flag}` for a builder, so that flag is given)"
    if matched:
        out += f"; the line that matched: {matched}"
    return out


def helper_denied(lines) -> bool:
    """True when any printed line holds a word of DENIAL_PHRASES. Used only for a run that exited 0 and made no commit."""
    for line in lines or ():
        text = str(line).lower().replace("\u2019", "'")
        if any(p in text for p in DENIAL_PHRASES):
            return True
    return False


ALREADY_DONE_SENTENCE = ("already_done: the builder changed no file of the task and every file the task lists was already there, "
                         "so nothing was built; umwayi did not check that those files are right")


def reason_for(cause):
    """(new state, reason word) for a cause. An unknown cause is a ValueError, never a guess."""
    try:
        return CAUSES[cause]
    except (KeyError, TypeError):
        raise ValueError("unknown cause") from None


# G-0036: the moves a fix try may make on top of TRANSITIONS (docs/goal-fix-loop-design.md, part 2). Only a move
# marked as a fix try may use them; W9 still holds for every other move out of `failed` or `in review`.
# G-0087: a task in review whose tests fail after publish merged main is a failed try with no builder run, so it goes
# straight to `failed`, or to `needs owner` when that try is the last of the cap (umwayi/goalpush.py).
FIX_TRANSITIONS = {
    "failed": ("running",),
    "in review": ("running", "failed", "needs owner"),
    "queued": ("running",),  # 2026-12-13: an answered task with work on its branch (`goalfix.holds_work`); the move itself is
    # one of the usual table, so the mark opens no new state
}


def can_move(old, new, fix_try=False):
    """True if the table allows the move. `plan` is the state before approval, and it only leads to `queued`.
    With `fix_try` True (exactly True), a failed or in review task may also make a move of FIX_TRANSITIONS."""
    if old == "plan":
        return new == "queued"
    if not (isinstance(old, str) and isinstance(new, str)):
        return False
    if new in TRANSITIONS.get(old, ()):
        return True
    return fix_try is True and new in FIX_TRANSITIONS.get(old, ())


def goal_state(states, stopped=False):
    """The state of a goal, read from its tasks (W9.R6.4). Never stored."""
    states = list(states)
    if not states:
        return "stopped" if stopped else "plan"
    if "failed" in states:
        return "failed"
    if "stopped" in states:
        return "stopped"
    if all(s == "merged" for s in states):
        return "merged"
    if "running" in states:
        return "active"
    first = next(s for s in states if s != "merged")
    return "active" if first == "queued" else "waiting"


_GOAL_ID = re.compile(r"G-[A-Z]?[0-9]{4,}")
_TASK_ID = re.compile(r"T-[0-9]{2}")
_BUSY = ("running", "in review", "failed", "stopped")


def idle_line(goal, tasks):
    """W60: the one line that says a goal is idle while tasks remain, or None. Pure: no file, no clock, no process.

    `goal` is the goal id and `tasks` the kept (not dropped) tasks of an approved goal that is not stopped, in their
    order, as (task id, state) pairs. A task that needs the owner wins: `Waiting for you: T-02 needs an answer.`
    (several are named in order). Otherwise, when a task is queued and none is running, in review, failed or stopped
    (exactly when `goal run` would start the next one), `Idle: N tasks queued and nothing is running. Next: python -m
    umwayi goal run G-0007`. Anything else, an unknown state or a bad id included, is None: nothing new is printed."""
    if not isinstance(goal, str) or not _GOAL_ID.fullmatch(goal):
        return None
    pairs = list(tasks)
    if not all(isinstance(p, tuple) and len(p) == 2 and isinstance(p[0], str) and _TASK_ID.fullmatch(p[0])
               and p[1] in STATES for p in pairs):
        return None
    owner = [tid for tid, state in pairs if state == "needs owner"]
    if owner:
        return f"Waiting for you: {', '.join(owner)} {'needs' if len(owner) == 1 else 'need'} an answer."
    queued = sum(1 for _tid, state in pairs if state == "queued")
    if not queued or any(state in _BUSY for _tid, state in pairs):
        return None
    word = "task" if queued == 1 else "tasks"
    return f"Idle: {queued} {word} queued and nothing is running. Next: python -m umwayi goal run {goal}"


# ----------------------------------------------------------------------------------------------- ids and names


def own_files(goal, task):
    """(status file, limits file) of a task, by right (W9.R4.6)."""
    _ids(goal, task)
    return (f"docs-parts/status-log/{goal}-{task}.md", f"docs-parts/known-limits/{goal}-{task}.md")


def branch_name(goal, task):
    _ids(goal, task)
    return f"umwayi/{goal.lower()}-{task.lower()}"


def _ids(goal, task):
    if not (isinstance(goal, str) and isinstance(task, str) and _GOAL_ID.fullmatch(goal) and _TASK_ID.fullmatch(task)):
        raise ValueError("bad goal or task id")


def roles_ok(guide, builder, tester):
    """W9.R2.2: the tester is not the builder, and neither is the guide. All three must be agent names."""
    names = (guide, builder, tester)
    if not all(isinstance(n, str) and _NAME.fullmatch(n) for n in names):
        return False
    return tester != builder and guide != builder


def weak_independence(a, b):
    """True when two agents share the platform and the model word: a warning, not a refusal (W9-Q2)."""
    try:
        return tuple(a) == tuple(b)
    except TypeError:
        return False


# ----------------------------------------------------------------------------------------------- the packet


CONTEXT_WHYS = ("private", "missing", "bad path")  # W55b: why one context entry was refused


# The owner, 2026-12-13 ("how do we ensure a guide does not produce weak plans"): three checks of where a plan puts its
# work, made before any judge is asked. The words of a plan refused by them:
NO_CONTEXT = "nocontext"  # a task changes code and names no file for the builder to read first
PLACE = "place"  # a new file at the top of the repo, or in a top folder that does not exist
UNUSED = "unused"  # a task adds a new code file and changes no file that is already there, so nothing uses it
TEST_ONLY = "testonly"  # the goal of a task is to add a test, and the task lists a code file that is not a test
LAYOUT_WORDS = (NO_CONTEXT, PLACE, UNUSED, TEST_ONLY)
# G-0179 T-01: the queue row asked for a planted fault test; the plan listed umwayi/goalrun.py and a check that changed
# what the code does, and the builder changed it. A goal that starts by adding a test is a test task.
# The test must be what is added: at most three words before it, and none that joins it to something else.
_TEST_GOAL = re.compile(r"(?:Add|Write)\s+(?:(?!(?:with|and|plus|its|for|of|to|in|on)\b)[A-Za-z0-9-]+\s+){0,3}tests?\b",
                        re.IGNORECASE)
CODE_SUFFIXES = (".py", ".js", ".jsx", ".ts", ".tsx", ".sh", ".go", ".rs")
_NOT_WIRING = ("tests", "docs", "docs-parts")  # top folders whose files do not make a new code file used


def layout_problem(files, context, kind, goal=""):
    """None, or the word of LAYOUT_WORDS that refuses one task of a plan. `kind(path)` says what a path is in the repo
    the plan is for: `file`, `dir` or None when nothing is there. Pure: fixed words only, never a path.

    A folder entry (it ends with `/`) is left alone. A test file is a file under `tests/` or named `test_*`."""
    def is_test(f):
        return f.split("/")[0] == "tests" or f.rsplit("/", 1)[-1].startswith("test_")

    plain = [f for f in files if not f.endswith("/")]
    if _TEST_GOAL.match(goal or "") and any(f.endswith(CODE_SUFFIXES) and not is_test(f) for f in plain):
        return TEST_ONLY
    new = [f for f in plain if kind(f) is None]
    for f in new:
        if "/" not in f or kind(f.split("/")[0]) != "dir":
            return PLACE
    code = [f for f in plain if f.endswith(CODE_SUFFIXES) and not is_test(f)]
    if code and not context:
        return NO_CONTEXT
    there = [f for f in plain if kind(f) == "file" and not is_test(f) and f.split("/")[0] not in _NOT_WIRING]
    if any(f in new for f in code) and not there:
        return UNUSED
    return None


COVERED = "covered"  # the word of a plan that is no plan: the work is already in the repository


UNRUNNABLE = "unrunnable"  # a check that only the task's own live run could answer: no tester can pass or fail it
# Only a check whose subject is the task itself (or its goal, run or build) and whose verb is what becomes of that run.
# A check that starts with another subject, such as `A test shows that a task reaches review`, is left alone.
_LIVE_RUN = re.compile(
    r"(?:the|this)\s+(?:task|goal|run|build)(?:'s\s+own\s+(?:run|build))?\s+(?:then\s+)?(?:"
    r"(?:reaches|gets\s+to|goes\s+to|arrives\s+(?:at|in)|ends\s+(?:up\s+)?in|enters)\s+(?:the\s+)?review\b"
    r"|is\s+merged\b"
    r"|(?:finishes|completes|ends|passes|succeeds)\s+(?:without|on\s+(?:its|the)\s+first)\b"
    r"|needs\s+no\s+(?:fix|owner|second|other)\b"
    r"|spends\s+no\b)",
    re.IGNORECASE)


def unrunnable_check(check):
    """True when the text of one acceptance check asks what becomes of the task's own live run. Pure."""
    return _LIVE_RUN.match(check) is not None


# G-0611: a check of the form `python3 -m unittest tests.X passes` runs a module. A module that neither exists nor is created by
# the plan can only fail with ModuleNotFoundError (run e2e28, G-M0094 T-01), so the plan check refuses it up front.
CHECK_MODULE = "check_module_missing"
_CHECK_MODULE = re.compile(r"python3?\s+-m\s+unittest\s+(?:-\w+\s+)*(tests?(?:\.\w+)+)")


def check_modules(text):
    """G-0720b: the test modules (`tests.x.y`) that one check sentence runs with `python3 -m unittest`, in order, once each. Pure."""
    out = []
    for m in _CHECK_MODULE.finditer(text if isinstance(text, str) else ""):
        if m.group(1) not in out:
            out.append(m.group(1))
    return out


def check_module_problem(checks, files, earlier, file_size):
    """None, or the first module (`tests.x.y`) that a check of `checks` runs with `python3 -m unittest` and that is not
    found: `tests/x/y.py` (or a package `tests/x/y/__init__.py`) is not a regular file of the repo (`file_size(path)` is
    None) and not in `files` (the task's own) or `earlier` (files of earlier tasks of the same plan, built first).
    With no `file_size` nothing can be looked up and None is returned. Pure."""
    if file_size is None:
        return None
    listed = set(f for f in files if isinstance(f, str)) | set(earlier)
    for check in checks:
        for m in _CHECK_MODULE.finditer(check):
            base = m.group(1).replace(".", "/")
            paths = (base + ".py", base + "/__init__.py")
            if not any(p in listed or file_size(p) is not None for p in paths):
                return m.group(1)
    return None


# G-M0004 T-01: the shape rules of one guide task, by the fixed word of the refusal. A refused plan keeps the task number and
# this word (never the plan's text); `goal show` and `goal status` print both with the rule in plain words. `size` (the
# minutes of a task) is left out on purpose: its plain word `refused (size)` is pinned by tests/goal/test_goal_words.py.
SHAPE_RULES = {
    "type": "each task is an object",
    "field": "each task has exactly the keys goal, context, checks, size and files",
    "goal": f"the goal is one sentence of {TEXT_MIN} to {TEXT_MAX} characters",
    "checks": f"1 to {MAX_CHECKS} checks, each one sentence of {TEXT_MIN} to {TEXT_MAX} characters",
    "files": f"1 to {MAX_FILES} files",
    CHECK_MODULE: "a check runs python3 -m unittest on a test module that does not exist and that the task does not list in its files",
    # G-0395 (Q-1147, owner 2026-12-21: every plan names an existing efficient system to copy from, so the guide does not plan lazily)
    "prior_art_missing": "each task has a prior_art line: NAME -- WHERE -- WHAT TO COPY",
    "prior_art_name": "the prior art NAME is 2 to 80 characters naming an outside system, library or pattern, not none, n/a or a file of this repo",
    "prior_art_where": "the prior art WHERE is a path that exists in the repo or an https address with a dot in its host",
    "prior_art_copy": "the prior art WHAT TO COPY is at least 4 words",
    "prior_art_repeated": "two tasks carry the same prior_art line",
    "no_research": "the plan has a sources line (Sources: R-0001, R-0003) naming stored research whose topic matches the goal",  # G-0657
}


_KEY_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,23}")


def bad_key_name(name):
    """R2-20: the name of a wrong key of a plan task, only when it is a short plain word; else `other`. Never a path or a sentence of the plan."""
    return name if isinstance(name, str) and _KEY_NAME.fullmatch(name) else "other"


class PlanError(ValueError):
    """A plan or packet that is refused. `word` is a fixed word, `index` the packet number (1 based) or 0. For a
    context entry that was refused (W55b), `entry` is its place in the packet's context list (1 based) and `why` one
    of CONTEXT_WHYS; otherwise 0 and None. For a context over MAX_CONTEXT_BYTES, `total` is its size in bytes;
    otherwise 0. Never the path text. `key` (R2-20): for `field` of one task, the first wrong key name (a plain word) or None."""

    def __init__(self, word, index=0, entry=0, why=None, protected=None, total=0, module=None, key=None):
        self.key = key
        super().__init__(f"plan refused: {word}" + (f" (packet {index})" if index else "")
                         + (f": a check of task {index} runs {module}, which does not exist and is not in the files of the task"
                            if module else ""))
        self.module = module  # for CHECK_MODULE: the module the check names (a name the plan made, shown on purpose)
        self.word = word
        self.index = index
        self.entry = entry
        self.why = why
        self.total = total
        self.protected = protected  # for `protected`: the PROTECTED list entry that matched, never the plan's own text


@dataclass(frozen=True)
class Packet:
    id: str
    goal: str
    context: tuple
    checks: tuple
    outcome: dict
    size: int
    model: str
    effort: str
    files: tuple
    budget_uu: int | None

    def to_dict(self):
        return {"id": self.id, "goal": self.goal, "context": list(self.context), "checks": list(self.checks),
                "outcome": dict(self.outcome), "size": self.size, "model": self.model, "effort": self.effort,
                "files": list(self.files), "budget_uu": self.budget_uu}

    def sha256(self):
        """The SHA-256 of the canonical JSON of the packet: sorted keys, no spaces (W9.R4.7)."""
        text = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        return hashlib.sha256(text.encode("ascii")).hexdigest()


PACKET_KEYS = ("id", "goal", "context", "checks", "outcome", "size", "model", "effort", "files", "budget_uu")
GUIDE_KEYS = ("goal", "context", "checks", "size", "files")
PRIOR_ART_KEY = "prior_art"
PRIOR_ART_SEP = " -- "
_PRIOR_ART_NOT_A_NAME = frozenset({"none", "n/a", "na", "nothing", "tbd", "new", "unknown"})
_PRIOR_ART_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ./-]{1,79}")
_PRIOR_ART_REPO_DOC = re.compile(r"\.(md|py|json|ya?ml|txt|toml|sh|cfg|ini)$", re.I)  # Q-1322: a name that is a file name cites a repo file
_PRIOR_ART_URL = re.compile(r"https://[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+(:\d+)?(/\S*)?")
PRIOR_ART_ENV = "UMWAYI_PRIOR_ART"


def prior_art_on(environ):
    """G-0395: the plan check of prior art is on unless the environment says `0` (the tests turn it off, like orientation)."""
    try:
        return str(environ.get(PRIOR_ART_ENV, "1")).strip() != "0"
    except AttributeError:
        return True


def prior_art_parts(value):
    """(name, where, copy) of one `NAME -- WHERE -- WHAT TO COPY` line, or None when the line is not that shape."""
    if not isinstance(value, str):
        return None
    parts = [x.strip() for x in value.split(PRIOR_ART_SEP)]
    return tuple(parts) if len(parts) == 3 and all(parts) else None


def prior_art_problem(raw, exists):
    """None, or a PlanError of a word of the prior_art rules (G-0395): every task of the plan `raw` (bytes of a plan that
    parse_plan accepted) has one line `NAME -- WHERE -- WHAT TO COPY`. NAME is 2 to 80 characters of a system, library or
    pattern, not none, n/a, nothing, tbd, new or unknown. WHERE is a path for which `exists(path)` is True, or an https
    address of a host with a dot (never fetched). WHAT TO COPY is at least 4 words. No two tasks carry the same line.
    Never the line's text in the error."""
    try:
        tasks = json.loads(raw)["tasks"]
    except (ValueError, KeyError, TypeError):
        return None
    seen = set()
    for i, t in enumerate(tasks, 1):
        got = prior_art_parts(t.get(PRIOR_ART_KEY)) if isinstance(t, dict) else None
        if got is None:
            return PlanError("prior_art_missing", i)
        name, where, copy = got
        if not _PRIOR_ART_NAME.fullmatch(name) or name.casefold() in _PRIOR_ART_NOT_A_NAME:
            return PlanError("prior_art_name", i)
        if _PRIOR_ART_REPO_DOC.search(name) or ("/" in name and bool(exists(name))):  # Q-1322: the system is an outside one, not a file of this repo
            return PlanError("prior_art_name", i)
        if where.startswith("https://"):
            ok = bool(_PRIOR_ART_URL.fullmatch(where))
        else:
            ok = _norm_parts(where) is not None and bool(exists(where))
        if not ok:
            return PlanError("prior_art_where", i)
        if len(copy.split()) < 4:
            return PlanError("prior_art_copy", i)
        key = (name.casefold(), where, copy.casefold())
        if key in seen:
            return PlanError("prior_art_repeated", i)
        seen.add(key)
    return None


def prior_art_lines(raw):
    """The accepted lines of a plan as `T-01: NAME (WHERE)` for the run log: never the copy text. [] when unreadable."""
    try:
        tasks = json.loads(raw)["tasks"]
        return [f"T-{i:02d}: {prior_art_parts(t[PRIOR_ART_KEY])[0]} ({prior_art_parts(t[PRIOR_ART_KEY])[1]})"
                for i, t in enumerate(tasks, 1)]
    except (ValueError, KeyError, TypeError, IndexError):
        return []


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


# G-0483 B: the lines of the rules card that the builder, tester and checker prompts carry (goalrun.rules_card). The planning prompt
# carries none, but a guide that copied one on a single line would pass the shape rule, so a check that starts like one is refused.
_RULES_LINE = re.compile(r"\s*(?:Rules? in force|- No, |- and \d+ more No rules|Shell commands that a Yes rule)", re.IGNORECASE)


def _check_ok(s):
    return _text_ok(s) and _RULES_LINE.match(s) is None


def _text_ok(s):
    return isinstance(s, str) and TEXT_MIN <= len(s) <= TEXT_MAX and s.isprintable() and not _SECOND_SENTENCE.search(s)


def _norm_parts(path):
    """The components of a repo-relative path, or None if the path is not a plain relative path."""
    if not isinstance(path, str) or not path or "\x00" in path or "\\" in path or path.startswith("/"):
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in path):
        return None
    parts = [p for p in path.split("/") if p not in ("", ".")]
    if not parts or ".." in parts:
        return None
    return parts


def _compare_form(parts):
    """The spelling used to compare with the protected list: case folded, no trailing dots or spaces."""
    return [p.casefold().rstrip(" .") for p in parts]


_PROTECTED_FORMS = tuple((tuple(_compare_form([p for p in name.split("/") if p])), name.endswith("/")) for name in PROTECTED)


def is_protected(path):
    """True if `path` names, or sits under, a protected file or folder, in any spelling (W9.R4.5)."""
    if isinstance(path, bytes):
        try:
            path = path.decode("utf-8")
        except UnicodeDecodeError:
            return True
    if not isinstance(path, str):
        return True
    raw = path.replace("\\", "/") if isinstance(path, str) else path
    # a `..` is resolved here for the comparison only; a plan that contains one is refused before this point
    norm = posixpath.normpath(raw.lstrip("/") or ".")
    if norm == "." or norm.startswith(".."):
        return False
    form = tuple(_compare_form([p for p in norm.split("/") if p]))
    for prot, _folder in _PROTECTED_FORMS:
        if form[:len(prot)] == prot:
            return True
    return False


def protected_entry(path):
    """The PROTECTED list entry that `path` is, or sits under, else None. It returns the list's own text and never `path`."""
    if not isinstance(path, str):
        return None
    norm = posixpath.normpath(path.replace("\\", "/").lstrip("/") or ".")
    if norm == "." or norm.startswith(".."):
        return None
    form = tuple(_compare_form([p for p in norm.split("/") if p]))
    for name, (prot, _folder) in zip(PROTECTED, _PROTECTED_FORMS):
        if form[:len(prot)] == prot:
            return name
    return None


def files_problem(entry, allow=()):
    """None if `entry` may be listed in `files`, else a fixed word: `files` or `protected`. `allow` (G-0339): exact entries
    that the panel approved for this task (`umwayi/guardask.py`); empty, as it is by default, changes nothing."""
    parts = _norm_parts(entry)
    if parts is None or any(c in entry for c in "*?[]"):
        return "files"
    if is_protected(entry):
        return None if entry in allow else "protected"
    return None


def _strict_loads(data):
    def pairs(items):
        keys = [k for k, _ in items]
        if len(keys) != len(set(keys)):
            raise _Dup()
        return dict(items)

    def no_float(_s):
        raise ValueError("not a whole number")

    def no_const(_s):
        raise ValueError("not json")

    return json.loads(data, object_pairs_hook=pairs, parse_float=no_float, parse_constant=no_const)


class _Dup(ValueError):
    pass


def _depth(v, d=0):
    """The nesting depth of containers: a scalar adds nothing."""
    if isinstance(v, dict):
        return max([d + 1] + [_depth(x, d + 1) for x in v.values()])
    if isinstance(v, list):
        return max([d + 1] + [_depth(x, d + 1) for x in v])
    return d


def parse_plan(data, file_size=None, is_private=None, kind=None, allow=(), trimmed=None):
    """The guide's plan object as bytes -> a tuple of Packets (T-01 ...), or a PlanError (W9.R4.2, W9.R5.3).

    `file_size(path)` gives the size of a regular, non-link file or None; `is_private(path)` is True for a private
    path. They are passed in so this module stays pure; with `file_size` left out the context files are not looked up.
    `trimmed` (G-0366), a list, turns on the one deterministic trim of a context over the size limit and receives one
    dict per trimmed task; left out, an over-limit context is refused as before.
    `kind(path)` gives `file`, `dir` or None for a path of the repo; with it each task is also checked by
    `layout_problem` (a PlanError with a word of LAYOUT_WORDS). Left out, as for a repo with no folders yet, it is not.
    """
    if not isinstance(data, (bytes, bytearray)):
        raise PlanError("encoding")
    if len(data) > MAX_PLAN_BYTES:
        raise PlanError("bytes")
    if bytes(data).startswith((b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff")):
        raise PlanError("encoding")
    try:
        text = bytes(data).decode("utf-8")
    except UnicodeDecodeError:
        raise PlanError("encoding") from None
    try:
        obj = _strict_loads(text)
    except _Dup:
        raise PlanError("duplicate") from None
    except RecursionError:
        raise PlanError("depth") from None
    except ValueError:
        raise PlanError("json") from None
    if _depth(obj) > MAX_DEPTH:
        raise PlanError("depth")
    if not isinstance(obj, dict):
        raise PlanError("type")
    if set(obj) == {"covered"} and obj["covered"] is True:
        # the guide found that the repository already does what the goal text asks for: no plan, and nothing to build.
        # `goal next` then closes the queue row the goal was planned from (the owner, 2026-12-12: no duplicate work).
        raise PlanError(COVERED)
    if set(obj) not in ({"tasks"}, {"tasks", "sources"}) or not isinstance(obj.get("sources", ""), str):  # G-0657: `sources` is the plan's `Sources:` line
        raise PlanError("field")
    tasks = obj["tasks"]
    if not isinstance(tasks, list):
        raise PlanError("type")
    if not 1 <= len(tasks) <= MAX_TASKS:
        raise PlanError("count")
    packets, total, built = [], 0, set()
    for i, t in enumerate(tasks, 1):
        packets.append(_guide_task(t, i, file_size, is_private, allow, trimmed))
        missing = check_module_problem(packets[-1].checks, packets[-1].files, built, file_size)
        if missing:
            raise PlanError(CHECK_MODULE, i, module=missing)
        built.update(packets[-1].files)
        total += packets[-1].size
        word = layout_problem(packets[-1].files, packets[-1].context, kind, packets[-1].goal) if kind is not None else None
        if word:
            raise PlanError(word, i)
    if total > MAX_TOTAL_MINUTES:
        raise PlanError("total")
    return tuple(packets)


def _trim_context(t, i, context, sizes, total, trimmed):
    """G-0366: a context over MAX_CONTEXT_BYTES loses the entries that the task also lists in its own `files`, largest
    first, only while it is over, and never down to nothing (a code task with no context is refused by the layout rule).
    The builder reads the files it changes anyway. An entry that the task's goal or a check names in its text is kept (G-0344
    point 2). Nothing else is left out, the limit does not move, and a total that
    still does not fit is refused as before with the first total. Without a `trimmed` list nothing is trimmed."""
    if trimmed is None or len(sizes) != len(context):
        raise PlanError("context", i, total=total)
    files = t.get("files")
    listed = set(f for f in files if isinstance(f, str)) if isinstance(files, list) else set()
    # G-0344 point 2: a file the task's own goal or check text names is never dropped, whatever the files list says.
    words = " ".join(x for x in [t.get("goal")] + (t.get("checks") if isinstance(t.get("checks"), list) else []) if isinstance(x, str))
    order = sorted((k for k, c in enumerate(context) if c in listed and c not in words), key=lambda k: (-sizes[k], k))
    keep, left, drop = set(range(len(context))), total, []
    for k in order:
        if left <= MAX_CONTEXT_BYTES or len(keep) <= 1:
            break
        keep.discard(k)
        left -= sizes[k]
        drop.append(k)
    if left > MAX_CONTEXT_BYTES:
        raise PlanError("context", i, total=total)
    trimmed.append({"task": i, "before_kb": (total + 1023) // 1024, "after_kb": (left + 1023) // 1024,
                    "dropped": len(drop)})
    return [c for k, c in enumerate(context) if k in keep], left


def _guide_task(t, i, file_size, is_private, allow=(), trimmed=None):
    if not isinstance(t, dict):
        raise PlanError("type", i)
    extra = sorted(str(k) for k in set(t) - set(GUIDE_KEYS) - {PRIOR_ART_KEY})  # G-0395: prior_art is checked after the shape, by prior_art_problem
    if extra:
        raise PlanError("field", i, key=bad_key_name(extra[0]))  # R2-20: name the key that is not allowed
    missing = [k for k in GUIDE_KEYS if k not in t]
    if missing:
        raise PlanError("field", i, key=missing[0])  # R2-20: name the key that is missing
    goal = t["goal"]
    if not _text_ok(goal):
        raise PlanError("goal", i)
    context = t["context"]
    if not isinstance(context, list) or len(context) > MAX_CONTEXT_FILES:
        raise PlanError("context", i)
    total = 0
    sizes = []
    for j, c in enumerate(context, 1):
        parts = _norm_parts(c)
        if parts is None:
            raise PlanError("context", i, j, "bad path")
        if is_private is not None and is_private(c):
            raise PlanError("context", i, j, "private")
        if file_size is not None:
            size = file_size(c)
            if not _int(size) or size < 0:
                raise PlanError("context", i, j, "missing")
            total += size
            sizes.append(size)
    if total > MAX_CONTEXT_BYTES:
        context, total = _trim_context(t, i, context, sizes, total, trimmed)
    checks = t["checks"]
    if not isinstance(checks, list) or not 1 <= len(checks) <= MAX_CHECKS or not all(_check_ok(c) for c in checks):
        raise PlanError("checks", i)
    if any(unrunnable_check(c) for c in checks):
        raise PlanError(UNRUNNABLE, i)
    size = t["size"]
    if not _int(size) or not MIN_SIZE <= size <= MAX_SIZE:
        raise PlanError("size", i)
    files = t["files"]
    if not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES:
        raise PlanError("files", i)
    for f in files:
        word = files_problem(f, allow)
        if word:
            raise PlanError(word, i, protected=protected_entry(f) if word == "protected" else None)
    return Packet(f"T-{i:02d}", goal, tuple(context), tuple(checks), {}, size, "", "", tuple(files), None)


_REMOVE_WORD = re.compile(r"\b(delet\w*|remov\w*)", re.I)


def declared_removed(packet, path):
    """G-0724d (Q-1834): True only when `path` is one of the task's files and a plan line of the task (a context or a check line) names that exact
    path and says delete or remove. The pre-publish revert gate waives exactly such a path and no other. Pure. Never raises."""
    try:
        if path not in packet.files:
            return False
        for line in (*packet.context, *packet.checks):
            if isinstance(line, str) and re.search(r"(?<![\w./-])" + re.escape(path) + r"(?![\w/-])", line) and _REMOVE_WORD.search(line):
                return True
    except (AttributeError, TypeError):
        pass
    return False


def fill_packet(packet, goal, model, effort, budget_uu, per_day):
    """The owner's fields (model, effort, budget) and the outcome, at approval. A bad value is a ValueError."""
    status, limits = own_files(goal, packet.id)
    if not (isinstance(model, str) and _MODEL.fullmatch(model)):
        raise ValueError("model")
    if effort != "" and effort not in EFFORTS:  # blank only for a platform that takes none (an OpenCode builder, W9.13)
        raise ValueError("effort")
    if not _int(budget_uu) or not _int(per_day) or not 1 <= budget_uu <= per_day:
        raise ValueError("budget")
    outcome = {"status_file": status, "limits_file": limits, "branch": branch_name(goal, packet.id)}
    return Packet(packet.id, packet.goal, packet.context, packet.checks, outcome, packet.size, model, effort, packet.files,
                  budget_uu)


def packet_from_dict(d):
    """A stored packet, read as strictly as a plan: exactly the ten fields (W9.R4.1)."""
    if not isinstance(d, dict) or set(d) != set(PACKET_KEYS):
        raise ValueError("packet fields")
    if not (isinstance(d["id"], str) and _TASK_ID.fullmatch(d["id"])):
        raise ValueError("packet id")
    if not (_text_ok(d["goal"]) and isinstance(d["context"], list) and isinstance(d["checks"], list)
            and isinstance(d["files"], list) and all(isinstance(x, str) for x in d["context"] + d["checks"] + d["files"])):
        raise ValueError("packet text")
    if not _int(d["size"]):
        raise ValueError("packet size")
    o = d["outcome"]
    if o != {} and not (isinstance(o, dict) and set(o) == {"status_file", "limits_file", "branch"}
                        and all(isinstance(v, str) for v in o.values())):
        raise ValueError("packet outcome")
    if not (isinstance(d["model"], str) and isinstance(d["effort"], str)):
        raise ValueError("packet owner fields")
    if d["budget_uu"] is not None and not _int(d["budget_uu"]):
        raise ValueError("packet budget")
    return Packet(d["id"], d["goal"], tuple(d["context"]), tuple(d["checks"]), dict(o), d["size"], d["model"], d["effort"],
                  tuple(d["files"]), d["budget_uu"])


# ----------------------------------------------------------------------------------------------- scope


def _scope_norm(path):
    """The normalized form of a changed path, or None if it is always a violation."""
    if isinstance(path, bytes):
        try:
            path = path.decode("utf-8")
        except UnicodeDecodeError:
            return None
    if not isinstance(path, str) or not path or "\x00" in path or "\\" in path or path.startswith("/"):
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in path):
        return None
    parts = [p for p in path.split("/") if p not in ("", ".")]
    if not parts or ".." in parts:
        return None
    return "/".join(parts)


MAX_DIFF_FILES = 40  # G-0043: the files of the builder's own diff named in the tester's and the check's prompts


def own_diff(changed):
    """G-0043: the files of the builder's own diff, as the tester and the guide's check are told them. `changed` are the
    paths of `git diff BASE BUILDER_TIP`, the diff the scope check passed, taken before the supervisor's merge step. A
    file only the merge step changed is never in it. Returns (shown, left_out): the plain printable paths, sorted, each
    once, at most MAX_DIFF_FILES, and how many other paths there were. Pure; never raises."""
    try:
        items = list(changed or ())
    except TypeError:
        return (), 0
    shown, other = set(), 0
    for c in items:
        n = _scope_norm(c)
        if n is None or not n.isprintable():
            other += 1
        else:
            shown.add(n)
    ordered = sorted(shown)
    return tuple(ordered[:MAX_DIFF_FILES]), other + max(len(ordered) - MAX_DIFF_FILES, 0)


def scope_violations(changed, files, own=()):
    """The changed paths that the packet does not allow (W9.R8.3). Always a violation: an absolute path, `..`, a backslash,
    a NUL or control character, bytes that are not UTF-8, a protected path unless it is one of the task's own two
    files. Comparing is case sensitive. The result lists the paths as they were given and never raises."""
    allowed_files, allowed_dirs = set(), []
    for f in list(files or ()):
        folder = isinstance(f, str) and f.endswith("/")
        n = _scope_norm(f)
        if n is None:
            continue
        if folder:
            allowed_dirs.append(n + "/")
        else:
            allowed_files.add(n)
    own_set = {n for n in (_scope_norm(o) for o in (own or ())) if n is not None}
    bad = []
    try:
        items = list(changed)
    except TypeError:
        return []
    for c in items:
        n = _scope_norm(c)
        if n is None:
            bad.append(c)
        elif n in own_set:
            continue
        elif is_protected(n):
            bad.append(c)
        elif n in allowed_files or any(n.startswith(d) for d in allowed_dirs):
            continue
        else:
            bad.append(c)
    return bad


# ----------------------------------------------------------------------------------------------- result lines


RESULT_WORDS = ("missing", "doubled", "nonce", "json", "shape", "size")


@dataclass(frozen=True)
class Parsed:
    ok: bool
    value: object = None
    word: str = ""
    raw: bytes = b""


def _fail(word):
    return Parsed(False, None, word)


def parse_result_line(text, tag, nonce, limit):
    """Find the one line that starts with `TAG ` in a helper's output and read `TAG NONCE JSON` from it (W9.R5.2).

    Total: any bytes or text give a Parsed, never an exception. Two different tagged lines are `doubled` and refused,
    so a forged line left in the repo cannot win by being first or last. The nonce must match; the JSON must be an
    object and the line at most `limit` bytes. Words: missing, doubled, nonce, json, shape, size.
    """
    try:
        if not (isinstance(nonce, str) and _NONCE.fullmatch(nonce)):
            return _fail("nonce")
        if isinstance(text, str):
            text = text.encode("utf-8", "replace")
        elif not isinstance(text, (bytes, bytearray)):
            return _fail("missing")
        prefix = tag.encode("ascii") + b" "
        found = []
        for ln in bytes(text).split(b"\n"):
            ln = ln.rstrip(b"\r")
            if ln.startswith(prefix) and ln not in found:
                found.append(ln)
        if not found:
            return _fail("missing")
        if len(found) > 1:
            return _fail("doubled")
        ln = found[0]
        if len(ln) > limit:
            return _fail("size")
        rest = ln[len(prefix):]
        want = nonce.encode("ascii") + b" "
        if not rest.startswith(want):
            return _fail("nonce")
        body = rest[len(want):]
        try:
            value = _strict_loads(body.decode("utf-8"))
        except (ValueError, RecursionError, UnicodeDecodeError):
            return _fail("json")
        if not isinstance(value, dict):
            return _fail("shape")
        return Parsed(True, value, "", body)
    except Exception:  # total by design: nothing a helper prints may crash the supervisor
        return _fail("json")


def _evidence_ok(s):
    return isinstance(s, str) and EVIDENCE_MIN <= len(s) <= EVIDENCE_MAX and s.isprintable()


def parse_verdict(text, nonce, count):
    """The tester's answer: exactly one entry per check number 1..count (W9.R8.5). value: ((n, verdict, evidence), ...)."""
    if not _int(count) or not 1 <= count <= MAX_CHECKS:
        return _fail("shape")
    r = parse_result_line(text, "UMWAYI-RESULT", nonce, MAX_RESULT_BYTES)
    if not r.ok:
        return r
    v = r.value
    if set(v) != {"checks"} or not isinstance(v["checks"], list) or len(v["checks"]) != count:
        return _fail("shape")
    seen = {}
    for c in v["checks"]:
        if not (isinstance(c, dict) and set(c) == {"n", "verdict", "evidence"}):
            return _fail("shape")
        n = c["n"]
        if not _int(n) or not 1 <= n <= count or n in seen:
            return _fail("shape")
        if c["verdict"] not in ("pass", "fail", "unclear") or not _evidence_ok(c["evidence"]):
            return _fail("shape")
        seen[n] = (n, c["verdict"], c["evidence"])
    return Parsed(True, tuple(seen[n] for n in sorted(seen)), "", r.raw)


def tester_no_checks(text, nonce, count):
    """G-0690i: True when the tester's one result line is a JSON object with no `checks` key, or an empty `checks` list, while the task has
    `count` (1 or more) checks to run. A task whose check list is empty by plan (count 0) is a different case and gives False: it has
    nothing to answer. Any other shape fault (wrong numbers, bad verdict) is not this fault and gives False. Pure, never raises."""
    if not _int(count) or count < 1:
        return False
    r = parse_result_line(text, "UMWAYI-RESULT", nonce, MAX_RESULT_BYTES)
    if not r.ok:
        return False
    return "checks" not in r.value or r.value["checks"] in ([], None)


CHECK_VERDICTS = ("accept", "reject", "unclear")
# G-0014: why the guide's check answer is what it is, in fixed words. The guide's reason text is never stored or shown.
CHECK_WHYS = ("checks", "scope", "tests", "evidence", "diff", "other")
MAX_WHY_CHECKS = 8  # the check numbers one answer may name
CHECK_NUMBER_MAX = 20  # a check number the answer names is 1 to this


def _why_checks_ok(checks):
    return (isinstance(checks, list) and len(checks) <= MAX_WHY_CHECKS
            and all(_int(n) and 1 <= n <= CHECK_NUMBER_MAX for n in checks) and len(set(checks)) == len(checks))


def parse_check(text, nonce):
    """The guide's check answer (W9.R8.6, G-0014): `UMWAYI-CHECK NONCE {"verdict": ..., "reason": ..., "why": ...,
    "checks": [...]}`. `why` (one of CHECK_WHYS) and `checks` (up to 8 numbers 1 to 20, no repeats) may each be left
    out, so an answer of the earlier shape parses as before. value: (verdict, reason, why or None, sorted check numbers)."""
    r = parse_result_line(text, "UMWAYI-CHECK", nonce, MAX_CHECK_BYTES)
    if not r.ok:
        return r
    v = r.value
    if not {"verdict", "reason"} <= set(v) <= {"verdict", "reason", "why", "checks"}:
        return _fail("shape")
    if v["verdict"] not in CHECK_VERDICTS or not _evidence_ok(v["reason"]):
        return _fail("shape")
    why = v.get("why")
    if "why" in v and why not in CHECK_WHYS:
        return _fail("shape")
    checks = v.get("checks", [])
    if not _why_checks_ok(checks):
        return _fail("shape")
    return Parsed(True, (v["verdict"], v["reason"], why, tuple(sorted(checks))), "", r.raw)
