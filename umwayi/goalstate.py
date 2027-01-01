"""Reads and writes the state files of a goal and its tasks, the strict goal entries in the logbook, and the locks that guard them.

Goal orchestration (W9.5): the state files of a goal, the strict `umwayi goal` logbook entries, the write order,
repair, the denial of expired approvals and the supervisor lock.

Nothing here starts an AI helper. The logbook is the record of state: a change is a logbook entry first and the files
follow it (W9.R13). Entries have fixed shapes, built and parsed here only (W9.R18). They hold ids, words, counts and
hashes, never the goal text, a prompt, a diff or helper output.

State lives under `.umwayi/goals/G-0007/` (mode 0700): `goal.json`, `plan.json`, `T-02.json` and `T-02.events.jsonl`.
`.umwayi/goal.lock` (mode 0600) is the lock of every record write (W9.R19, G-0063). The locks that last for a whole run
are in `umwayi/goalrun.py`: the run lock of a task run and the plan lock of a planning run (G-0120).
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import time
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from umwayi import askclock, fsutil, goalbudget, goallog, goalpacket as gp, logbook, taskqueue, watched
from umwayi.errors import UmwayiError

try:
    import fcntl
except ImportError:  # for example on Windows
    fcntl = None

SOURCE = "umwayi goal"
GOALS_REL = ".umwayi/goals"
LOCK_REL = ".umwayi/goal.lock"
MAX_GOAL_FILE = 8 * 1024
MAX_TASK_FILE = 64 * 1024
MAX_TEXT = 1000
ROLES = ("guide", "builder", "tester", "check")
GOAL_STOP_REASONS = gp.REASONS["stopped"] + ("budget",)
RECORD_FAILED = "umwayi could not write its record, so it stopped (exit 2)"
_BUSY = {errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES}


class GoalError(UmwayiError):
    """A refusal: nothing was changed (exit 2). Never quotes a path, a packet or an OS message."""


class LogMismatch(GoalError):
    """Q-1988: the task file and the logbook name different states for one task, so a state entry written now would not
    follow the entries before it and every later read of the goals would fail. Nothing is written."""


class RecordFailed(GoalError):
    """A record write failed at `step` (0 queue, 1 check, 2 entry, 3 file, 4 event, 5 tidy). The supervisor must stop."""

    def __init__(self, step, cause=""):
        super().__init__(RECORD_FAILED)
        self.step = step
        self.cause = cause  # G-0694e (S3-08, S2-10, S1-16): the class of what failed and the step, never a path or an OS message


class GoalLockBusy(UmwayiError):
    """Another umwayi goal command holds the lock (exit 3)."""


class EntryError(UmwayiError):
    """A `umwayi goal` entry that is not one of the fixed shapes, or a sequence the state table does not allow."""


# ------------------------------------------------------------------------------------------------ files

_GOAL_ID = re.compile(r"^G-[A-Z]?\d{4,}$")
_TASK_ID = re.compile(r"^T-\d{2}$")
_NAME = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
GOAL_KEYS = ("version", "goal", "text", "length", "text_sha256", "created", "guide", "guide_model", "guide_effort",
             "plan_budget_uu", "plan_hours", "wait_hours", "plan", "approved", "builder", "tester", "goal_budget_uu",
             "tester_model", "tester_effort", "stopped", "refused")
TASK_KEYS = ("version", "id", "state", "reason", "seq", "dropped", "packet", "sha256", "approval", "base", "branch", "tip",
             "commit", "spent_uu")
TASK_STATES = gp.STATES + ("plan", "dropped")


def _real_dir(path, create):
    if os.path.islink(path):
        raise GoalError("a state folder is a link, so nothing was done")
    if os.path.lexists(path):
        if not os.path.isdir(path):
            raise GoalError("a state folder is not a folder, so nothing was done")
    elif create:
        os.mkdir(path, 0o700)
    return Path(path)


def goals_dir(root, create=False):
    root = Path(root)
    _real_dir(root / ".umwayi", create)
    return _real_dir(root / GOALS_REL, create)


def goal_dir(root, goal, create=False):
    if not (isinstance(goal, str) and _GOAL_ID.fullmatch(goal)):
        raise GoalError("bad goal id")
    base = goals_dir(root, create)
    return _real_dir(base / goal, create)


def _task_id(task):
    if not (isinstance(task, str) and _TASK_ID.fullmatch(task)):
        raise GoalError("bad task id")
    return task


def _read_json(path, limit, what):
    if os.path.islink(path):
        raise GoalError(f"the {what} file is a link, so nothing was done")
    try:
        data = fsutil.read_regular(path, limit)
    except OSError:
        raise GoalError(f"the {what} file cannot be read (missing, not a regular file or too big)") from None
    try:
        obj = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        raise GoalError(f"the {what} file is not valid JSON") from None
    if not isinstance(obj, dict):
        raise GoalError(f"the {what} file has the wrong shape")
    return obj


# W55a: the measured spend of the planning run, in UU, written once the run has ended (planned or refused). A goal file
# from before W55a has no such key, so the key is optional; when it is there it is a whole number of 0 or more.
PLAN_SPENT_KEY = "plan_spent_uu"
# W55b: where the first refused context entry of a refused plan was ({"task": N, "entry": N, "why": WORD}), never its
# path. Optional: only a plan refused for one context entry has it.
REFUSED_CONTEXT_KEY = "refused_context"
# A plan refused because one task's context is over the size limit ({"task": N, "total_kb": K, "limit_kb": L}), never
# a path. K is rounded up, so it is always over L. Optional.
REFUSED_SIZE_KEY = "refused_size"
# The first protected path of a plan refused as `protected` ({"task": N, "entry": ENTRY}). ENTRY is the text of the
# protected list (goalpacket.PROTECTED) that matched, never the plan's own path. Optional.
REFUSED_PROTECTED_KEY = "refused_protected"
# G-M0004 T-01: the task and the shape rule of a plan refused for one task's shape ({"task": N, "rule": WORD}, WORD one of
# goalpacket.SHAPE_RULES), never the plan's text. Optional.
REFUSED_SHAPE_KEY = "refused_shape"
# G-0095: the last Ask me first of the guide run of a plan refused as `builder` ({"type": ACTION_TYPE} and, for a shell
# call, "command": its first word), in the fixed words of block_words. Never the rest of the command. Optional.
REFUSED_ASK_KEY = "refused_ask"
# Muse try 6, fix 3 (Q-0655): the exit code of the guide run of a plan refused as `builder`, fixed numbers only.
# Optional: only a plan refused as builder has it.
REFUSED_EXIT_KEY = "refused_exit"
# Muse try 6, fix 3 (Q-0655): how many requests the guide run of a plan refused as `builder` made, read from the
# settled report of the run in the logbook (never the helper's output). Optional: only a plan refused as builder
# has it.
REFUSED_REQUESTS_KEY = "refused_requests"
# Muse try 6, fix 3 (Q-0655): the fixed word for a plan refused as `builder` whose requests equal the guide agent's
# `max_turns` (agents.yaml, claude-code only). True when they are equal, absent otherwise.
REFUSED_MAX_TURNS_KEY = "refused_max_turns"
# G-0543: the last printed line of the guide run of a plan refused as `builder`, scrubbed to plain words (`last_line_words`), at most 120
# characters. It says why a guide that exits at once (no login, no credit, a wrong flag) did so. Optional.
REFUSED_LAST_KEY = "refused_last"
LAST_LINE_MAX = 120
_LAST_URL = re.compile(r"https?://\S+")
_LAST_BAD = re.compile(r"[^A-Za-z0-9 _.:=,-]+")
_LAST_BAD_SLASH = re.compile(r"[^A-Za-z0-9 _.:=,/-]+")  # G-0686e (R1-28): the log line keeps a slash, so `umwayi/codemap.py` is not `umwayi codemap.py`; the stored refusal word (`_LAST_OK`) does not
_LAST_OK = re.compile(r"[A-Za-z0-9 _.:=,-]{1,120}")
# Muse try 6, step 18 (Q-0604): how the goal is published. "task" is one pull request per task, as before; "goal" is
# one pull request for the whole goal. Optional: a goal approved before this key keeps going as "task".
PR_MODE_KEY = "pr_mode"
PR_MODES = ("task", "goal")
# Muse try 7, budget: the allowances granted on this goal, oldest first. Optional: only a goal with a grant has it.
# Each entry holds the task, the UU added, the goal budget left at the grant, and the day. The logbook words are a
# closed list, so the grant lives here and in the printed lines, not in the logbook.
ALLOWANCES_KEY = "allowances"


def _check_refused_ask(c):
    if not (isinstance(c, dict) and set(c) in ({"type"}, {"type", "command"}) and c["type"] in BLOCK_TYPES):
        raise GoalError("the goal file has the wrong shape")
    if "command" in c and not (c["type"] in BLOCK_SHELL_TYPES and isinstance(c["command"], str)
                               and re.fullmatch(BLOCK_COMMAND_RX, c["command"])):
        raise GoalError("the goal file has the wrong shape")
    return c


def refused_ask_words(c):
    """`last Ask me first: action type tool_bash, command word git`."""
    return f"last Ask me first: action type {c['type']}{_command_part(c)}"


def _check_refused_exit(v):
    if not (isinstance(v, int) and not isinstance(v, bool) and -255 <= v <= 255):
        raise GoalError("the goal file has the wrong shape")
    return v


def _check_refused_requests(v):
    if not (isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 999_999_999):
        raise GoalError("the goal file has the wrong shape")
    return v


def last_line_words(lines, limit=LAST_LINE_MAX, slash=False):
    """G-0543: the last non empty line of the printed lines as plain words: secrets, emails and home paths redacted, links and every
    character outside letters, digits, space and `_.:=,-` dropped, words of 31 or more characters dropped, at most LAST_LINE_MAX
    characters (`limit`, G-0586: 200 for the no commit line). None when nothing is left. Never raises."""
    try:
        from umwayi import feedback
        text = next((str(x) for x in reversed(list(lines or [])) if str(x).strip()), "")
        text = _LAST_URL.sub(" ", feedback.redact(text)[0])
        words = [w for w in (_LAST_BAD_SLASH if slash else _LAST_BAD).sub(" ", text).split() if len(w) <= 30]
        from umwayi import logline
        out = logline.cut_words(" ".join(words).strip(), limit)  # G-0686e (R1-28): cut at a word, with `...`
        return out or None
    except Exception:  # noqa: BLE001  a log line never fails for this
        return None


def _check_refused_last(v):
    if not (isinstance(v, str) and _LAST_OK.fullmatch(v) and v == v.strip()):
        raise GoalError("the goal file has the wrong shape")
    return v


def _check_refused_max_turns(v):
    if v is not True:
        raise GoalError("the goal file has the wrong shape")
    return v


def refused_run_words(g):
    """`, exit code 1, 12 requests, max_turns`: how the guide run of a plan refused as `builder` ended, fixed
    words and numbers only (muse try 6, fix 3, Q-0655). Only the keys that are there are named; "" when none are."""
    parts = []
    code = g.get(REFUSED_EXIT_KEY)
    if isinstance(code, int) and not isinstance(code, bool):
        parts.append(f"exit code {code}")
    n = g.get(REFUSED_REQUESTS_KEY)
    if isinstance(n, int) and not isinstance(n, bool):
        parts.append(f"{n} requests")
    if g.get(REFUSED_MAX_TURNS_KEY) is True:
        parts.append("max_turns")
    last = g.get(REFUSED_LAST_KEY)
    if isinstance(last, str) and _LAST_OK.fullmatch(last):
        parts.append(f"last line: {last}")
    return (", " + ", ".join(parts)) if parts else ""


def _check_refused_context(c):
    if not (isinstance(c, dict) and set(c) == {"task", "entry", "why"} and c["why"] in gp.CONTEXT_WHYS
            and all(isinstance(c[k], int) and not isinstance(c[k], bool) and 1 <= c[k] <= 999 for k in ("task", "entry"))):
        raise GoalError("the goal file has the wrong shape")
    return c


def _check_refused_size(c):
    if not (isinstance(c, dict) and set(c) == {"task", "total_kb", "limit_kb"}
            and all(isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 999_999_999 for v in c.values())
            and c["task"] <= 999 and c["total_kb"] > c["limit_kb"]):
        raise GoalError("the goal file has the wrong shape")
    return c


def refused_size_words(c):
    """`task 2, 250 KB of context, limit 200 KB`: never a path."""
    return f"task {c['task']}, {c['total_kb']} KB of context, limit {c['limit_kb']} KB"


def _check_refused_protected(c):
    if not (isinstance(c, dict) and set(c) == {"task", "entry"} and c["entry"] in gp.PROTECTED
            and isinstance(c["task"], int) and not isinstance(c["task"], bool) and 1 <= c["task"] <= 999):
        raise GoalError("the goal file has the wrong shape")
    return c


def refused_protected_words(c):
    """`task 1, docs-parts/`: the task and the protected list entry that matched, never the plan's own path."""
    return f"task {c['task']}, {c['entry']}"


def _check_refused_shape(c):
    if not (isinstance(c, dict) and set(c) in ({"task", "rule"}, {"task", "rule", "key"}) and c["rule"] in gp.SHAPE_RULES
            and isinstance(c["task"], int) and not isinstance(c["task"], bool) and 1 <= c["task"] <= 999
            and ("key" not in c or (isinstance(c["key"], str) and gp.bad_key_name(c["key"]) == c["key"]))):  # R2-20: the wrong key of a `field` refusal
        raise GoalError("the goal file has the wrong shape")
    return c


def refused_shape_words(c):
    """`task 2, rule checks (1 to 8 checks, each one sentence of 10 to 200 characters)`: the task and the shape rule that
    refused it, never the plan's text."""
    key = f", wrong or missing key: {c['key']}" if c.get("key") else ""  # R2-20: the name of the key, so the plan can be mended
    return f"task {c['task']}, rule {c['rule']} ({gp.SHAPE_RULES[c['rule']]}){key}"


def refused_context_words(c):
    """`task 1, entry 2, private`: the place of the refused context entry and why, never its path."""
    return f"task {c['task']}, entry {c['entry']}, {c['why']}"


def _check_allowances(v):
    if not isinstance(v, list):
        raise GoalError("the goal file has the wrong shape")
    for e in v:
        if not isinstance(e, dict) or set(e) != {"task", "uu", "left", "day"}:
            raise GoalError("the goal file has the wrong shape")
        if not (isinstance(e["task"], str) and _TASK_ID.fullmatch(e["task"])):
            raise GoalError("the goal file has the wrong shape")
        if not (isinstance(e["uu"], int) and not isinstance(e["uu"], bool) and e["uu"] >= 1):
            raise GoalError("the goal file has the wrong shape")
        if not (isinstance(e["left"], int) and not isinstance(e["left"], bool) and e["left"] >= 0):
            raise GoalError("the goal file has the wrong shape")
        _check_allowance_day(e["day"])
    return v


def _check_goal(obj, goal):
    keys = set(obj) - {PLAN_SPENT_KEY, REFUSED_CONTEXT_KEY, REFUSED_SIZE_KEY, REFUSED_PROTECTED_KEY, REFUSED_SHAPE_KEY, REFUSED_ASK_KEY,
                       REFUSED_EXIT_KEY, REFUSED_REQUESTS_KEY, REFUSED_MAX_TURNS_KEY, REFUSED_LAST_KEY, PR_MODE_KEY, ALLOWANCES_KEY, ROUNDS_KEY, REASONS_KEY, PLAN_RECHECKS_KEY}
    if keys != set(GOAL_KEYS) or obj["goal"] != goal or obj["version"] != 1:
        raise GoalError("the goal file has the wrong shape")
    if PR_MODE_KEY in obj and obj[PR_MODE_KEY] not in PR_MODES:
        raise GoalError("the goal file has the wrong shape")
    if REFUSED_ASK_KEY in obj:
        _check_refused_ask(obj[REFUSED_ASK_KEY])
    if REFUSED_EXIT_KEY in obj:
        _check_refused_exit(obj[REFUSED_EXIT_KEY])
    if REFUSED_REQUESTS_KEY in obj:
        _check_refused_requests(obj[REFUSED_REQUESTS_KEY])
    if REFUSED_MAX_TURNS_KEY in obj:
        _check_refused_max_turns(obj[REFUSED_MAX_TURNS_KEY])
    if REFUSED_LAST_KEY in obj:
        _check_refused_last(obj[REFUSED_LAST_KEY])
    if REFUSED_CONTEXT_KEY in obj:
        _check_refused_context(obj[REFUSED_CONTEXT_KEY])
    if REFUSED_SIZE_KEY in obj:
        _check_refused_size(obj[REFUSED_SIZE_KEY])
    if REFUSED_PROTECTED_KEY in obj:
        _check_refused_protected(obj[REFUSED_PROTECTED_KEY])
    if REFUSED_SHAPE_KEY in obj:
        _check_refused_shape(obj[REFUSED_SHAPE_KEY])
    if PLAN_SPENT_KEY in obj:
        v = obj[PLAN_SPENT_KEY]
        if not (isinstance(v, int) and not isinstance(v, bool) and v >= 0):
            raise GoalError("the goal file has the wrong shape")
    if ALLOWANCES_KEY in obj:
        _check_allowances(obj[ALLOWANCES_KEY])
    if PLAN_RECHECKS_KEY in obj:
        n = obj[PLAN_RECHECKS_KEY]
        if not (isinstance(n, int) and not isinstance(n, bool) and 0 <= n <= MAX_RECHECKS):
            raise GoalError("the goal file has the wrong shape")
    if ROUNDS_KEY in obj:
        n = obj[ROUNDS_KEY]
        if not (isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= MAX_PLAN_ROUNDS):
            raise GoalError("the goal file has the wrong shape")
    if REASONS_KEY in obj:
        r = obj[REASONS_KEY]
        ok = (isinstance(r, dict) and set(r) in ({"words", "titles"}, {"words", "titles", "files"}, {"words", "titles", "files", "suggested_files"}) and isinstance(r["words"], dict) and len(r["words"]) <= 12
              and all(isinstance(k, str) and re.fullmatch(r"[a-z_]{1,24}", k) and isinstance(v, int) and not isinstance(v, bool)
                      and 1 <= v <= 2 for k, v in r["words"].items())
              and isinstance(r["titles"], list) and len(r["titles"]) <= 8
              and all(isinstance(t, str) and len(t) <= 160 for t in r["titles"])
              and (r.get("files") is None or (isinstance(r["files"], list) and len(r["files"]) <= 6
                                              and all(isinstance(t, str) and re.fullmatch(r"[A-Za-z0-9_./ ()-]{1,160}", t)
                                                      for t in r["files"])))
              and (r.get("suggested_files") is None or (isinstance(r["suggested_files"], list) and len(r["suggested_files"]) <= 6
                                                        and all(isinstance(t, str) and re.fullmatch(r"[A-Za-z0-9_./-]{1,200}", t)
                                                                for t in r["suggested_files"]))))
        if not ok:
            raise GoalError("the goal file has the wrong shape")
    return obj


def _with_plan_spent(g, plan_spent_uu):
    if plan_spent_uu is None:
        return dict(g)
    if not (isinstance(plan_spent_uu, int) and not isinstance(plan_spent_uu, bool) and plan_spent_uu >= 0):
        raise GoalError("the plan spend must be a whole number of UU")
    return dict(g, **{PLAN_SPENT_KEY: plan_spent_uu})


def plan_used_uu(g):
    """The UU the planning run counts for in what `status`, `report` and the goal map show: the measured spend when
    the run recorded it (W55a), else, for a goal from before W55a, the plan budget once a plan exists (the old,
    safe over-count). The caps of the supervisor still count the whole plan budget."""
    if PLAN_SPENT_KEY in g:
        return int(g[PLAN_SPENT_KEY])
    return int(g["plan_budget_uu"]) if g["plan"] is not None or g["approved"] else 0


# W56: a builder blocked by the rules gate. The words come from fixed lists only: the answer is No or Ask me first, the
# action type one of BLOCK_TYPES (any other tool type is `tool_other`), the rule an id of rules.yaml or `none` when no
# rule matched (an id that rules.yaml no longer holds is `unlisted`). Never a command, a path or any other argument.
BLOCKED_KEY = "blocked"
BLOCK_ANSWERS = ("No", "Ask me first")
BLOCK_TYPES = tuple("tool_" + n for n in (
    # the Kiro tool ids of adapters/kiro/rules.example.yaml
    "read_file", "grep_search", "execute_bash", "execute_pwsh", "fs_write", "fs_append", "str_replace", "delete_file",
    # the tools of adapters/common/umwayi_gate.py FIELDS (Claude Code and the generic adapter)
    "bash", "powershell", "write", "edit", "multiedit", "read", "notebookedit", "glob", "grep", "webfetch", "websearch",
    "agent",
    # the shell tool of rules.SHELL_TYPES that is in neither list above (W55b)
    "shell",
    # G-0620: the write tools of OpenCode and Muse that were shown as tool_other (a patch is a write)
    "apply_patch", "patch", "write_file", "edit_file",
    # the fixed words of umwayi_gate.type_for, and the word for every other tool
    "mcp", "unknown", "long_name", "other"))
BLOCK_RULE_RX = r"[a-z0-9][a-z0-9_-]{0,99}"
# W55b: the first word of a blocked shell command, in the shape of rules.command_word (`other` for any other word)
BLOCK_COMMAND_RX = r"[a-z][a-z_.+-]{0,21}[0-9]{0,2}"
# G-0629: the plain tool name of a `tool_other` block (the lowercase name behind `tool_`), so the owner sees which tool it was
BLOCK_TOOL_RX = r"[a-z0-9_]{1,24}"
BLOCK_EXTRA_RX = rf"(?:, command word {BLOCK_COMMAND_RX}| \(tool {BLOCK_TOOL_RX}\))?"
BLOCK_SHELL_TYPES = ("tool_bash", "tool_powershell", "tool_execute_bash", "tool_execute_pwsh", "tool_shell")  # rules.SHELL_TYPES
BLOCK_KEYS = {"rule", "answer", "type"}


def block_words(rule_id, answer, action_type, rule_ids, command=None):
    """The fixed words of one block: {"rule", "answer", "type"}, and "command" (W55b) for a shell call whose entry named
    the first word of its command. `rule_ids` is the set of ids in rules.yaml now."""
    if answer not in BLOCK_ANSWERS:
        raise ValueError("answer")
    if rule_id is None:
        rule = "none"
    elif isinstance(rule_id, str) and re.fullmatch(BLOCK_RULE_RX, rule_id) and rule_id in rule_ids:
        rule = rule_id
    else:
        rule = "unlisted"
    if action_type in BLOCK_TYPES:
        kind = action_type
    elif isinstance(action_type, str) and action_type.startswith("tool_mcp_"):
        kind = "tool_mcp"  # a Kiro MCP tool is mcp_SERVER_TOOL: the server and tool names are not kept
    else:
        kind = "tool_other"
    out = {"rule": rule, "answer": answer, "type": kind}
    if command is not None and kind in BLOCK_SHELL_TYPES:
        out["command"] = command if isinstance(command, str) and re.fullmatch(BLOCK_COMMAND_RX, command) else "other"
    if kind == "tool_other" and isinstance(action_type, str) and action_type.startswith("tool_"):
        name = action_type[len("tool_"):]  # G-0629: only a plain lowercase name; never a path or an input
        if re.fullmatch(BLOCK_TOOL_RX, name):
            out["tool"] = name
    return out


def _check_blocked(b):
    if not (isinstance(b, dict) and set(b) in (BLOCK_KEYS, BLOCK_KEYS | {"command"}, BLOCK_KEYS | {"tool"}) and b["answer"] in BLOCK_ANSWERS
            and b["type"] in BLOCK_TYPES and isinstance(b["rule"], str) and re.fullmatch(BLOCK_RULE_RX, b["rule"])):
        raise GoalError("the task file has the wrong shape")
    if "command" in b and not (b["type"] in BLOCK_SHELL_TYPES and isinstance(b["command"], str)
                               and re.fullmatch(BLOCK_COMMAND_RX, b["command"])):
        raise GoalError("the task file has the wrong shape")
    if "tool" in b and not (b["type"] == "tool_other" and isinstance(b["tool"], str) and re.fullmatch(BLOCK_TOOL_RX, b["tool"])):
        raise GoalError("the task file has the wrong shape")
    return b


def _command_part(b):
    if "tool" in b:
        return f" (tool {b['tool']})"  # G-0629
    return f", command word {b['command']}" if "command" in b else ""


def block_sentence(b, agent=None, platform=None):
    """`rule kiro-ask-shell gave Ask me first for action type tool_execute_bash` (or `no rule gave ...`), and for a shell
    call `..., command word git` (W55b). G-0619: with `agent` and `platform` (names from agents.yaml, checked) it ends
    `, builder NAME on PLATFORM`, so the owner sees which helper was blocked. The stored block record is unchanged."""
    who = "no rule" if b["rule"] == "none" else f"rule {b['rule']}"
    tail = ""
    if isinstance(agent, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", agent):
        tail = f", builder {agent}" + (f" on {platform}" if isinstance(platform, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", platform) else "")
    return f"{who} gave {b['answer']} for action type {b['type']}{_command_part(b)}{tail}"


# W54: the measured spend of each role of a task, in UU, kept when every run of that role was settled with a measured
# reading; `null` once one was not. Optional, so older task files read. It is the goal history a proposal reads.
MEASURED_KEY = "measured_uu"
MEASURED_ROLES = ("builder", "tester", "check")


def _check_measured(m):
    if not (isinstance(m, dict) and set(m) <= set(MEASURED_ROLES)
            and all(v is None or (isinstance(v, int) and not isinstance(v, bool) and v >= 0) for v in m.values())):
        raise GoalError("the task file has the wrong shape")
    return m


# The owner, 2026-12-13: the helpers take turns for each task, not for each goal (G-0169 gave Muse two pull requests in a
# row). Optional, so older task files read: a task with no such key has the builder and the tester of its goal.
ROLES_KEY = "roles"
ROLE_FIELDS = ("builder", "tester", "tester_model", "tester_effort")
# Q-1923: {role: [drawn at the plan's approval, the seat now]} for a role that the start of the task drew again. Optional, so older task files read.
REDRAWN_KEY = "redrawn"
REDRAWN_ROLES = ("builder", "tester", "guide")


def _check_redrawn(r):
    if not (isinstance(r, dict) and set(r) <= set(REDRAWN_ROLES) and all(
            isinstance(v, list) and len(v) == 2 and all(isinstance(x, str) and _NAME.fullmatch(x) for x in v) for v in r.values())):
        raise GoalError("the task file has the wrong shape")
    return r


def _check_roles(r):
    if not (isinstance(r, dict) and set(r) == set(ROLE_FIELDS) and all(isinstance(v, str) for v in r.values())
            and _NAME.fullmatch(r["builder"]) and _NAME.fullmatch(r["tester"]) and r["builder"] != r["tester"]
            and len(r["tester_model"]) <= 64 and len(r["tester_effort"]) <= 16):
        raise GoalError("the task file has the wrong shape")
    return r


# Muse try 7, budget: the one allowance of a task answered yes with its budget spent. Optional, so older task
# files read. Both keys go together: the UU added to the task budget once, and the day it was granted.
# G-0437: the causes the panel or the loop already answered for this task by itself (`umwayi/needsyou.py`): fixed words, so a
# second automatic answer for the same cause is refused and the owner gets it. Optional, so older task files read.
AUTO_KEY = "auto_answered"
# G-0441 (owner, 2026-12-22): a cause the panel answered is rechecked up to 5 times per task; `recheck_counts` is cause word -> how
# many automatic answers it got. Optional, so older task files read.
RECHECK_KEY = "recheck_counts"
MAX_RECHECKS = 5
# G-0437 (owner, 2026-12-22): a plan the judges refused is made again from its queue row with their reasons. `plan_rounds` is the
# round of this goal's plan (1 for the first); `plan_reasons` the fixed reason words with their counts and the task sentences
# of the refused plan, which the next planning text carries as data (`goal._next_text`).
ROUNDS_KEY = "plan_rounds"
REASONS_KEY = "plan_reasons"
# G-0446 (owner, 2026-12-22): a plan vote that split is voted again up to MAX_RECHECKS times; `plan_rechecks` counts them. Optional.
PLAN_RECHECKS_KEY = "plan_rechecks"
MAX_PLAN_ROUNDS = 6  # G-0440: the first plan and 5 replans
_AUTO_WORD = re.compile(r"^[a-z_]{1,32}$")
ALLOWANCE_UU_KEY = "allowance_uu"
ALLOWANCE_AT_KEY = "allowance_at"
# G-0568: a fix try moved the tip of an earlier task that this task was stacked on. `restack_wanted` is the list of those earlier
# task ids, written on the LATER task with `write_task` under the goal lock. The integration gate (G-0569) reads it. Optional.
RESTACK_KEY = "restack_wanted"
_ALLOWANCE_DAY_RX = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _check_allowance_day(v):
    if not (isinstance(v, str) and _ALLOWANCE_DAY_RX.fullmatch(v)):
        raise GoalError("the task file has the wrong shape")
    try:
        datetime.strptime(v, "%Y-%m-%d")
    except ValueError:
        raise GoalError("the task file has the wrong shape") from None
    return v


def task_roles(g, t) -> dict:
    """The builder, the tester and the tester's model and effort of one task: its own (`ROLES_KEY`), else its goal's."""
    own = (t or {}).get(ROLES_KEY)
    if own:
        return dict(own)
    return {k: g.get(k) for k in ROLE_FIELDS}


def goal_for_task(g, t) -> dict:
    """A copy of the goal record in which the builder and the tester are those of this task. Never written back."""
    return dict(g, **task_roles(g, t))


def builder_of(root, goal, task):
    """The builder of one task, read from the records: its own, else its goal's (also when the task file cannot be
    read). None when the goal cannot be read."""
    try:
        g = read_goal(root, goal)
    except (GoalError, OSError, KeyError, TypeError, ValueError):
        return None
    try:
        t = read_task(root, goal, task)
    except (GoalError, OSError, KeyError, TypeError, ValueError):
        t = None
    return task_roles(g, t).get("builder")


def _check_task(obj, task):
    keys = set(obj) - {BLOCKED_KEY, MEASURED_KEY, ROLES_KEY, REDRAWN_KEY, ALLOWANCE_UU_KEY, ALLOWANCE_AT_KEY, AUTO_KEY, RECHECK_KEY, RESTACK_KEY}
    if keys != set(TASK_KEYS) or obj["id"] != task or obj["version"] != 1 or obj["state"] not in TASK_STATES:
        raise GoalError("the task file has the wrong shape")
    if BLOCKED_KEY in obj:
        _check_blocked(obj[BLOCKED_KEY])
    if not (isinstance(obj["seq"], int) and not isinstance(obj["seq"], bool) and obj["seq"] >= 0):
        raise GoalError("the task file has the wrong shape")
    if MEASURED_KEY in obj:
        _check_measured(obj[MEASURED_KEY])
    if ROLES_KEY in obj:
        _check_roles(obj[ROLES_KEY])
    if REDRAWN_KEY in obj:
        _check_redrawn(obj[REDRAWN_KEY])
    if AUTO_KEY in obj:
        auto = obj[AUTO_KEY]
        if not (isinstance(auto, list) and len(auto) <= 8 and all(isinstance(w, str) and _AUTO_WORD.fullmatch(w) for w in auto)):
            raise GoalError("the task file has the wrong shape")
    if RESTACK_KEY in obj:
        ids = obj[RESTACK_KEY]
        if not (isinstance(ids, list) and len(ids) <= 99 and all(isinstance(i, str) and _TASK_ID.fullmatch(i) for i in ids)
                and len(set(ids)) == len(ids)):
            raise GoalError("the task file has the wrong shape")
    if RECHECK_KEY in obj:
        counts = obj[RECHECK_KEY]
        if not (isinstance(counts, dict) and len(counts) <= 8 and all(
                isinstance(k, str) and _AUTO_WORD.fullmatch(k) and isinstance(v, int) and not isinstance(v, bool)
                and 0 <= v <= MAX_RECHECKS for k, v in counts.items())):
            raise GoalError("the task file has the wrong shape")
    if (ALLOWANCE_UU_KEY in obj) != (ALLOWANCE_AT_KEY in obj):
        raise GoalError("the task file has the wrong shape")
    if ALLOWANCE_UU_KEY in obj:
        if not (isinstance(obj[ALLOWANCE_UU_KEY], int) and not isinstance(obj[ALLOWANCE_UU_KEY], bool)
                and obj[ALLOWANCE_UU_KEY] >= 1):
            raise GoalError("the task file has the wrong shape")
        _check_allowance_day(obj[ALLOWANCE_AT_KEY])
    try:
        gp.packet_from_dict(obj["packet"])
    except ValueError:
        raise GoalError("the task file has the wrong shape") from None
    return obj


def read_goal(root, goal):
    return _check_goal(_read_json(goal_dir(root, goal) / "goal.json", MAX_GOAL_FILE, "goal"), goal)


def read_task(root, goal, task):
    _task_id(task)
    return _check_task(_read_json(goal_dir(root, goal) / f"{task}.json", MAX_TASK_FILE, "task"), task)


def _dump(obj, limit):
    data = (json.dumps(obj, sort_keys=True, indent=1) + "\n").encode("utf-8")
    if len(data) > limit:
        raise GoalError("a state file would be too big")
    return data


def _write_file(path, data):
    """The one write of a state file: atomic, mode 0600. A test replaces this to inject a fault."""
    fsutil.atomic_write(Path(path), data, 0o600)


def write_goal(root, goal, obj):
    _write_file(goal_dir(root, goal) / "goal.json", _dump(_check_goal(obj, goal), MAX_GOAL_FILE))


def write_task(root, goal, task, obj):
    _task_id(task)
    _write_file(goal_dir(root, goal) / f"{task}.json", _dump(_check_task(obj, task), MAX_TASK_FILE))


def mark_restack(root, goal, task, only=None):
    """G-0568: a fix try changed the tip of `task`. Every LATER task of the goal that was built on it (it is not dropped, and it has a
    branch tip: in review, failed, needs owner or stopped) gets `task` in its `restack_wanted`. A queued task builds on the new
    tip by itself. G-0577: a task that is running now has no tip yet but was started on the old one, so it is marked too; and with
    `only` (the ids of the tasks that were stacked on `task`) no other task is marked. The caller holds the goal lock. One atomic
    `write_task` per marked task; a task that cannot be read is skipped. Returns the ids marked."""
    marked = []
    for later in list_tasks(root, goal):
        if later <= task:
            continue
        try:
            t = read_task(root, goal, later)
        except (GoalError, OSError):
            continue
        if only is not None and later not in only:
            continue
        if t["dropped"] or t["state"] in ("queued", "merged") or not (t.get("tip") or t["state"] == "running"):
            continue
        have = list(t.get(RESTACK_KEY) or [])
        if task in have:
            continue
        write_task(root, goal, later, dict(t, **{RESTACK_KEY: sorted(have + [task])}))
        marked.append(later)
    return marked


def list_goals(root):
    d = goals_dir(root)
    if not d.exists():
        return []
    return sorted(p.name for p in d.iterdir() if _GOAL_ID.fullmatch(p.name) and p.is_dir() and not p.is_symlink())


def list_tasks(root, goal):
    d = goal_dir(root, goal)
    return sorted(p.stem for p in d.glob("T-??.json") if _TASK_ID.fullmatch(p.stem))


def events_path(root, goal, task):
    return goal_dir(root, goal) / f"{_task_id(task)}.events.jsonl"


def pause_path(root, goal, task):
    """Q-1934: the marker a task writes while its builder waits at a usage limit (the epoch second the wait ends). Not a task file (`T-??.json`)."""
    return goal_dir(root, goal) / f"{_task_id(task)}.paused"


def _logged_goal_ids(root):
    ids = set()
    for e in logbook.read_checked(root):
        if e.source == SOURCE:
            ids |= {m for m in re.findall(r"G-[A-Z]?\d{4,}", e.added)}
    return ids


SIDE_ENV = "UMWAYI_QUEUE_SIDE"  # the one word for queue rows and goals (umwayi/taskqueue.py side_letter)


def goal_side(goal) -> str:
    """`M` for `G-M0007`, "" for `G-0007` (the owner's own machine). Pure."""
    return goal[2] if len(goal) > 2 and goal[2].isalpha() else ""


def goal_number(goal) -> int:
    """7 for `G-0007` and for `G-M0007`. Pure."""
    return int(goal[3:] if goal_side(goal) else goal[2:])


def goal_key(goal) -> tuple:
    """Sort key: the number first, then the side, so G-0007 and G-M0007 keep a fixed order."""
    return (goal_number(goal), goal_side(goal))


def goal_side_word(environ=None) -> str:
    """The side word of this process: one capital letter, or "". Anything else is "" too."""
    word = (os.environ if environ is None else environ).get(SIDE_ENV, "")
    return word if re.fullmatch(r"[A-Z]", word or "") else ""


def next_goal_id(root, side=None):
    """One more than the highest goal of this side. A side counts only its own goals: Modal's `G-M0001` and the Mac's
    `G-0001` never meet in a counter, so they never share a claim name, a branch or a folder."""
    side = goal_side_word() if side is None else side
    ids = list(list_goals(root)) + list(_logged_goal_ids(root))
    nums = [goal_number(g) for g in ids if goal_side(g) == side]
    return f"G-{side}{max(nums, default=0) + 1:04d}"


# ------------------------------------------------------------------------------------------------ the lock


@contextmanager
def lock(root):
    """The one supervisor per root (W9.R19.3): flock on `.umwayi/goal.lock`. Held means exit 3."""
    if fcntl is None:
        raise GoalError("file locking is not available here, so nothing was done")
    _real_dir(Path(root) / ".umwayi", True)
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(Path(root) / LOCK_REL, flags, 0o600)
    except OSError:
        raise GoalError("the goal lock cannot be opened (is it a link or a folder?)") from None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            if e.errno in _BUSY:
                raise GoalLockBusy("another umwayi goal command holds the goal lock (.umwayi/goal.lock). "
                                   "Nothing was done.") from None
            raise GoalError("the operating system refused the goal lock") from None
        try:
            yield
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
    finally:
        os.close(fd)


def task_lock_rel(goal, task) -> str:
    return f".umwayi/task-{goal}-{task}.lock"


STALE_TASK_LOCK_S = 21600  # G-0686c (R1-21): a task lock taken longer ago than this (six hours, as `goalclaim.STALE_CLAIM_S`) is not a live run's
STALE_RELEASES: list = []  # G-0686c: the fixed lines of the locks released as stale; the goal loop says each once (`take_stale_releases`)


def take_stale_releases() -> list:
    """G-0686c: the lines of the stale task locks released since the last call, oldest first. The caller says them."""
    out = list(STALE_RELEASES)
    del STALE_RELEASES[:]
    return out


def _stale_task_lock(root, goal, task, pid, alive) -> bool:
    """G-0686c (R1-21, e2e34 lines 110-117, 165-166: "another umwayi goal run (process 1333)" for a task nobody ran, 25 hours after the
    claim). True when the lock file names a process that is gone, or when it was taken more than STALE_TASK_LOCK_S ago. A lock that
    this process holds in its own call stack is never stale (its own pid and a recent time). As a lease that expires (a Kubernetes
    Lease is taken over when its renew time is old), a lock nobody renewed is let go: the file is unlinked, and the next open makes a
    new one. A live run holds the old file's flock until it ends and never meets the new one, so only a holder that cannot run is cut loose."""
    try:
        age = time.time() - os.stat(Path(root) / task_lock_rel(goal, task)).st_mtime
    except OSError:
        return False
    if pid is not None and not alive:
        why = f"process {pid} is gone"
    elif age > STALE_TASK_LOCK_S:
        why = f"it was taken {int(age // 3600)} h ago, longer than a slice"
    else:
        return False
    try:
        os.unlink(Path(root) / task_lock_rel(goal, task))
    except OSError:
        return False
    STALE_RELEASES.append(f"Lock: the task lock of goal {goal} task {task} was held by nobody who runs ({why}), so it was released and the task goes on.")
    return True


@contextmanager
def task_lock(root, goal, task):
    """G-0686c: `_task_lock_once`, and when it finds the lock busy with a stale holder, the lock is released and taken once more."""
    with ExitStack() as stack:
        try:
            stack.enter_context(_task_lock_once(root, goal, task))
        except GoalLockBusy:
            pid, alive = task_holder(root, goal, task)
            if not _stale_task_lock(root, goal, task, pid, alive):
                raise
            stack.enter_context(_task_lock_once(root, goal, task))
        yield


@contextmanager
def _task_lock_once(root, goal, task):
    """G-0256 (L-03): the one supervisor of one task. A flock on `.umwayi/task-GOAL-TASK.lock`, held by `supervise` for as long
    as it runs that task. Two task runs on one root each hold their own, so a task with a free lock and the state `running` has no
    supervisor, whatever else runs. Never waited for: held means `GoalLockBusy`. The kernel frees it when its holder dies."""
    if fcntl is None:
        raise GoalError("file locking is not available here, so nothing was done")
    if not (isinstance(goal, str) and re.fullmatch(r"G-[A-Z]?\d{4,}", goal) and isinstance(task, str) and re.fullmatch(r"T-\d{2}", task)):
        raise GoalError("a task lock needs a goal id and a task id")
    _real_dir(Path(root) / ".umwayi", True)
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(Path(root) / task_lock_rel(goal, task), flags, 0o600)
    except OSError:
        raise GoalError("the task lock cannot be opened (is it a link or a folder?)") from None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            if e.errno in _BUSY:
                pid, alive = task_holder(root, goal, task)  # G-0681a (RB-03): the refusal names who holds it
                who = f" (process {pid})" if pid and alive else ""
                raise GoalLockBusy(f"another umwayi goal run{who} works on goal {goal} task {task}. Nothing was done.") from None
            raise GoalError("the operating system refused the task lock") from None
        try:
            os.ftruncate(fd, 0)  # G-0681a: the holder writes its process id, so a refusal can name it; the flock, not the file, is the lock
            os.pwrite(fd, f"{os.getpid()}\n".encode("ascii"), 0)
        except OSError:
            pass
        try:
            yield
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
    finally:
        os.close(fd)


def task_holder(root, goal, task):
    """G-0681a (RB-03): (pid, alive) of the process that last took the task lock, read from the lock file; (None, False) when it names none.
    The flock is the lock and the kernel frees it when its holder dies, so a dead pid in the file never blocks a start (`task_free` reads
    the flock, not the pid). `alive` is only for the words of a refusal. Reads only."""
    try:
        with open(Path(root) / task_lock_rel(goal, task), "rb") as f:
            pid = int(f.read(32).split()[0])
    except (OSError, ValueError, IndexError):
        return None, False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return pid, False
    except OSError:
        return pid, True  # not ours to signal, but it exists
    return pid, True


def _parent_of(pid):
    """G-0689b: the parent process id of `pid` from `/proc/PID/stat` (Linux, so also Modal), or None when it cannot be read. Reads only."""
    try:
        with open(f"/proc/{int(pid)}/stat", "rb") as f:
            return int(f.read(512).rsplit(b")", 1)[1].split()[1])  # fields after the command name: state, ppid
    except (OSError, ValueError, IndexError):
        return None


def holder_is_own_lane(root, goal, task, me=None, parent_of=None) -> bool:
    """G-0689b (R1-21, e2e34 lines 110-117: "Fix try 1 of 3 starts by itself" then "waits ... another umwayi goal run (process 1333)" for a task
    that the loop's own build lane was running): True when the process that holds the task lock is this process, or a LANE of this loop, that
    is a process with the same parent (the driver starts every lane as its own child, `deploy/driver.py` with `lanes`; flock is per open
    file, so a second open by the same process or a sibling lane meets the lock too). Such a holder is ours: the caller waits for the lane
    and says so, it is no foreign run. `me` is `(pid, parent pid)` and `parent_of(pid)` the parent lookup (tests). A holder that is gone is
    not a lane. Reads only."""
    pid, alive = task_holder(root, goal, task)
    if pid is None or not alive:
        return False
    mine = me if me is not None else (os.getpid(), os.getppid())
    if pid == mine[0]:
        return True
    parent = (parent_of or _parent_of)(pid)
    return parent is not None and parent == mine[1]


def budget_lock_rel(goal) -> str:
    return f".umwayi/budget-{goal}.lock"


def reserve_rel(goal, task) -> str:
    return f".umwayi/reserve-{goal}-{task}.uu"


@contextmanager
def budget_lock(root, goal):
    """G-0572: the goal budget lock. A flock on `.umwayi/budget-GOAL.lock`, taken for the few lines that decide whether a task
    may start and write its reservation, then let go (never held across a run). A second start waits its turn (a short wait,
    the kernel frees the lock when its holder dies), so two starts in the same instant see each other's reservation."""
    if fcntl is None:
        raise GoalError("file locking is not available here, so nothing was done")
    if not (isinstance(goal, str) and re.fullmatch(r"G-[A-Z]?\d{4,}", goal)):
        raise GoalError("a budget lock needs a goal id")
    _real_dir(Path(root) / ".umwayi", True)
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(Path(root) / budget_lock_rel(goal), flags, 0o600)
    except OSError:
        raise GoalError("the budget lock cannot be opened (is it a link or a folder?)") from None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
        except OSError:
            raise GoalError("the operating system refused the budget lock") from None
        try:
            yield
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
    finally:
        os.close(fd)


def write_reserve(root, goal, task, uu) -> None:
    """The reservation of a task that starts: what it may still spend, in UU. Written under the budget lock."""
    p = Path(root) / reserve_rel(goal, task)
    _real_dir(p.parent, True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(f"{int(uu)}\n", encoding="utf-8")
    os.replace(tmp, p)


def clear_reserve(root, goal, task) -> None:
    try:
        os.unlink(Path(root) / reserve_rel(goal, task))
    except OSError:
        pass


def reserved_tasks(root, goal, tasks) -> list:
    """The tasks of `tasks` with a reservation whose supervisor lives (it holds the task lock). A reservation whose
    supervisor died is stale and does not count."""
    out = []
    for tk in tasks:
        if os.path.lexists(Path(root) / reserve_rel(goal, tk)) and not task_free(root, goal, tk):
            out.append(tk)
    return out


def task_free(root, goal, task) -> bool:
    """True when no supervisor holds the lock of this task (or it has no lock file yet). A probe that makes no file."""
    try:
        if not os.path.lexists(Path(root) / task_lock_rel(goal, task)):
            return True
        with task_lock(root, goal, task):
            return True
    except (GoalLockBusy, GoalError):  # busy, or it cannot be probed: not free
        return False


def lock_free(root):
    p = Path(root) / LOCK_REL
    if not os.path.lexists(p):
        return True
    try:
        with lock(root):
            return True
    except GoalLockBusy:
        return False
    except GoalError:
        return False


# ------------------------------------------------------------------------------------------------ entry shapes

_ID = {"g": r"G-[A-Z]?\d{4,}", "t": r"T-\d{2}"}
_NAME_RX = r"[a-z][a-z0-9-]{0,31}"
_HEX_RX = r"[0-9a-f]{8,64}"
_H8_RX = r"[0-9a-f]{8}"
_BRANCH_RX = r"umwayi/g-[a-z]?\d{4,}-t-\d{2}"
_DT_RX = r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}"
_STATE_RX = "|".join(re.escape(s) for s in gp.STATES)
_REASON_RX = "|".join(sorted({re.escape(r) for rs in gp.REASONS.values() for r in rs}))
_ROLE_RX = "|".join(ROLES)
# The word of a plan refusal. The plain shape stays, and the fixed words of goalpacket.SHAPE_RULES join it (G-M0189
# T-01): they carry underscores (no_research, prior_art_missing, check_module_missing), and a plan refused by one of
# them could not be written to its record before. The writer (plan_refused_entry) and the reader (the plan_bad fact
# and the plan_refused shape) share this one pattern, so they agree, as _REASON_RX does for the state reasons.
_WORD_RX = "|".join([r"[a-z]{3,12}"] + [re.escape(w) for w in sorted(gp.SHAPE_RULES)])
_N = r"\d{1,9}"

# name -> (template, {slot: regex}). A checked line is a sequence of these sentences and nothing else.
FACTS = {
    "none": ("Nothing else was checked.", {}),
    "kill": ("Kill switch off.", {}),
    "rules": ("Rules check Yes (goal_start).", {}),
    "packet": ("Packet {h} unchanged.", {"h": _H8_RX}),
    "lock": ("Run lock free.", {}),
    "spent": ("Spent {a} of {b} UU.", {"a": _N, "b": _N}),
    "scope": ("Scope: {n} files, all allowed.", {"n": _N}),
    "tester": ("Tester {name}: {p} of {m} checks pass.", {"name": _NAME_RX, "p": _N, "m": _N}),
    "guide": ("Guide {name}: {word}.", {"name": _NAME_RX, "word": "accept|reject|unclear"}),
    "queue": ("Queue row added first.", {}),
    "default_no": ("Default answer No.", {}),
    "row_closed": ("Queue row closed.", {}),
    "roles": ("The tester and the guide are not the builder.", {}),
    "plan_ok": ("The plan passed every check.", {}),
    "plan_bad": ("First problem: {word}.", {"word": _WORD_RX}),
    # W54: the budgets the owner took from the system's proposal at approval (task ids and UU, and the goal budget)
    "proposed": ("Proposed and accepted: {items}.",
                 {"items": r"(?:T-\d{2} \d{1,9}(?:, T-\d{2} \d{1,9})*(?:; goal budget \d{1,9})?|goal budget \d{1,9})"}),
    # W55b: the place of the first refused context entry of a plan and why, never the path
    "plan_context": ("Context entry {entry} of task {task}: {why}.",
                     {"entry": r"\d{1,3}", "task": r"\d{1,3}", "why": "|".join(gp.CONTEXT_WHYS)}),
    # a context over the size limit: the task and both sizes, never a path
    "plan_size": ("Context of task {task}: {total} KB, limit {limit} KB.",
                  {"task": r"\d{1,3}", "total": _N, "limit": _N}),
    # the task of a plan refused as protected and the protected list entry that matched, never the plan's own path
    "plan_protected": ("Protected path of task {task}: {entry}.",
                       {"task": r"\d{1,3}", "entry": "|".join(re.escape(x) for x in gp.PROTECTED)}),
    # G-0095: the last Ask me first of the guide run of a plan refused as builder, fixed words only
    "plan_ask": ("Last Ask me first of the guide run: action type {type}{cmd}.",
                 {"type": "|".join(BLOCK_TYPES), "cmd": BLOCK_EXTRA_RX}),
    # W78 5(g): counts only, per task: the rules' refusals and Ask me first answers the umwayi checks wrote while the task ran, and
    # the watched-file findings
    "counted": ("Counted from the logbook since the task started: {no} No, {ask} Ask me first, {guard} guard findings.",
                {"no": r"\d{1,6}", "ask": r"\d{1,6}", "guard": r"\d{1,6}"}),
    # W78 step 3: which watched files changed during a run, by the fixed names of umwayi/watched.py, never a path or a word of a helper
    # W78 step 8 (W41 C2): how many tool calls the platform reported and no hook checked; the ids are in the agent's own entry
    "unchecked_calls": ("Tool calls with no check entry during the run: {n}.", {"n": r"\d{1,5}"}),
    "guard_files": ("Guard files changed during the run: {names}.", {"names": (
        "(?:" + "|".join(re.escape(x) for x in watched.NAMES) + ")(?:, (?:" + "|".join(re.escape(x) for x in watched.NAMES) + "))*")}),
    "main_ok": ("The local main is not behind origin/main.", {}),
    "no_leftover": ("No leftover.", {}),
    "clean_base": ("Clean at base.", {}),
    "gate_ok": ("Gate checks passed for the worktree.", {}),
    "wt_count": ("Worktrees in the root: {a} of {b}.", {"a": _N, "b": _N}),
    "wt_clean": ("The worktree was clean.", {}),
    "wt_removed": ("The command git worktree remove ran without force.", {}),
    "branch_kept": ("The branch {branch} was kept.", {"branch": _BRANCH_RX}),
    # W55a: the fixed word of the cause of a failed task (a key of goalpacket.CAUSES), never any content
    "cause": ("Cause: {word}.", {"word": "|".join(sorted(gp.CAUSES))}),
    # the fixed word of the parser for a tester or guide answer that could not be read (result_unparsed), never the answer
    "unparsed": ("Unparsed answer of the {role}: {word}.", {"role": "tester|check", "word": "|".join(gp.RESULT_WORDS)}),
    # W56: the rule and the action type of the call that blocked the builder, fixed words only (block_words)
    "blocked": ("Blocked: {who} gave {answer} for action type {type}{cmd}.",
                {"who": rf"no rule|rule {BLOCK_RULE_RX}", "answer": "|".join(BLOCK_ANSWERS),
                 "type": "|".join(BLOCK_TYPES), "cmd": BLOCK_EXTRA_RX}),
}


def blocked_fact(b):
    """The `blocked` fact of the fixed words of one block."""
    _check_blocked(b)
    return ("blocked", {"who": "no rule" if b["rule"] == "none" else f"rule {b['rule']}", "answer": b["answer"],
                        "type": b["type"], "cmd": _command_part(b)})


def _blocked_of_fact(d):
    who = d["who"]
    out = {"rule": "none" if who == "no rule" else who[len("rule "):], "answer": d["answer"], "type": d["type"]}
    if d.get("cmd"):
        if d["cmd"].startswith(" (tool "):
            out["tool"] = d["cmd"][len(" (tool "):-1]
        else:
            out["command"] = d["cmd"][len(", command word "):]
    return out
NOT_DONE = {
    "text": "The goal text, the prompt and the helper's output were not recorded.",
    "nodiff": "No diff, file content or helper output was recorded. Nothing was pushed or merged.",
    "nothing": "Nothing was started and nothing was answered.",
    "wt": "Nothing was pushed or merged. The owner's working copy was not touched.",
    "nodelete": "No branch was deleted and nothing was forced.",
    "counts": "Only three numbers were kept. A count is not proof of obedience: a helper with none may never have tried, and a "
              "count says nothing of what was not asked.",
}


def _compile(template, slots):
    out, pos = [], 0
    for m in re.finditer(r"\{(\w+)\}", template):
        out.append(re.escape(template[pos:m.start()]))
        out.append(f"(?P<{m.group(1)}>{slots[m.group(1)]})")
        pos = m.end()
    out.append(re.escape(template[pos:]))
    return re.compile("".join(out))


_FACT_RX = {name: _compile(t, s) for name, (t, s) in FACTS.items()}
_SENTENCE_SPLIT = re.compile(r"(?<=\.) (?=[A-Z])")


def _checked(facts):
    out = []
    for item in facts:
        try:
            name, args = item
            template, slots = FACTS[name]
        except (KeyError, TypeError, ValueError):
            raise ValueError("unknown fact") from None
        text = template.format(**args)
        if not _FACT_RX[name].fullmatch(text):
            raise ValueError(f"fact {name} value '{_shown(text)}' is outside its pattern")
        out.append(text)
    if not out:
        raise ValueError("a checked line needs a fact")
    return " ".join(out)


def _parse_checked(text):
    facts = []
    for sentence in _SENTENCE_SPLIT.split(text):
        for name, rx in _FACT_RX.items():
            m = rx.fullmatch(sentence)
            if m:
                facts.append((name, m.groupdict()))
                break
        else:
            raise EntryError("a umwayi goal entry is not one of the fixed shapes")
    return facts


def _entry(when, added, facts, not_done):
    return logbook.Entry(when, SOURCE, added, _checked(facts), NOT_DONE[not_done])


def _rx_field(rx):
    """G-0638: the name of the pattern constant (`_NAME_RX` -> `name`), so an error says which field failed."""
    for key, val in globals().items():
        if key.startswith("_") and isinstance(val, str) and val is rx and key != "_rx":
            name = key.strip("_").removesuffix("_RX").lower()
            return "number" if name == "n" else (name or "value")
    for kind, val in _ID.items():
        if val is rx:
            return kind + " id"
    return "value"


def _shown(value):
    """The value in an error: short, printable, and never more than 40 characters."""
    text = value if isinstance(value, str) else repr(value)
    text = "".join(ch if ch.isprintable() else "?" for ch in text)
    return text if len(text) <= 40 else text[:37] + "..."


def _need(rx, value, field=None):
    if not (isinstance(value, str) and re.fullmatch(rx, value)):
        raise ValueError(f"{field or _rx_field(rx)} '{_shown(value)}' is outside its pattern")
    return value


def pattern_error(e, goal, task=None):
    """G-0638 (R6): the GoalError for a ValueError of a record pattern. It names the goal (and task) and the field, as an
    API validation error names the field and the value, so the loop's line `no plan was made` says what to fix."""
    where = f"goal {goal}" + (f" task {task}" if task else "")
    return GoalError(f"a value of the change is outside its pattern ({where}): {e}")


def _gid(g):
    return _need(_ID["g"], g)


def _tid(t):
    return _need(_ID["t"], t)


def _list(ids):
    ids = [_tid(i) for i in ids]
    return ",".join(ids) if ids else "none"


FIX_MARK = ", fix try"  # G-0047: the end of the added line of a state entry made under the fix try mark


def fix_move_ok(old, new):
    """G-0047: True if a move under the fix try mark is listed in goalpacket FIX_TRANSITIONS. Nothing else is."""
    return isinstance(old, str) and isinstance(new, str) and new in gp.FIX_TRANSITIONS.get(old, ())


def state_entry(when, goal, task, old, new, reason, role=None, agent=None, cap_uu=None, branch=None, tip=None, base=None,
                commit=None, facts=None, not_done="text", fix_try=False, by=None, words=None):
    if fix_try is not True and fix_try is not False:
        raise ValueError("the fix try mark is True or False")
    if (by is None) != (words is None) or (by is not None and not (goallog.chat_by(by) and goallog.chat_words(words))):
        raise ValueError("by and words go together and fit their pattern")
    move_ok = fix_move_ok(old, new) if fix_try else (gp.can_move(old, new) and old != "plan")
    if not move_ok or reason not in gp.REASONS.get(new, ()):
        raise ValueError("not a move of the state table")
    s = f"Goal {_gid(goal)} task {_tid(task)}: {old} to {new} (reason {reason})"
    if (role is None) != (agent is None):
        raise ValueError("role and agent go together")
    if role is not None:
        if role not in ROLES:
            raise ValueError("role")
        s += f", role {role}, agent {_need(_NAME_RX, agent)}"
    if cap_uu is not None:
        s += f", cap {_need(_N, str(cap_uu))} UU"
    if branch is not None or tip is not None:
        s += f", branch {_need(_BRANCH_RX, branch)}, tip {_need(_HEX_RX, tip)}"
    if base is not None:
        s += f", base {_need(_HEX_RX, base)}"
    if commit is not None:
        s += f", commit {_need(_HEX_RX, commit)}"
    if by is not None:
        s += f", claimed by {by}: \"{words}\""
    if fix_try:
        s += FIX_MARK
    return _entry(when, s, facts or [("none", {})], not_done)


def started_entry(when, goal, length, h8, guide, plan_uu):
    return _entry(when, f"Goal {_gid(goal)} started: goal text {_need(_N, str(length))} characters sha256 {_need(_H8_RX, h8)}, "
                        f"guide {_need(_NAME_RX, guide)}, plan budget {_need(_N, str(plan_uu))} UU", [("none", {})], "text")


def planned_entry(when, goal, agent, packets, minutes, length, h8):
    return _entry(when, f"Goal {_gid(goal)} planned by agent {_need(_NAME_RX, agent)}: {_need(_N, str(packets))} packets, "
                        f"{_need(_N, str(minutes))} minutes, goal text {_need(_N, str(length))} characters sha256 "
                        f"{_need(_H8_RX, h8)}", [("plan_ok", {})], "text")


KEPT_PLAN_REL = "plan.kept.json"


def plan_accepted_entry(when, goal, cost, old_budget):
    return _entry(when, f"Goal {_gid(goal)} kept plan accepted: cost {_need(_N, str(cost))} UU, "
                        f"old plan budget {_need(_N, str(old_budget))} UU",
                  [("spent", {"a": str(cost), "b": str(old_budget)})], "text")


def plan_refused_entry(when, goal, agent, word, context=None, protected=None, ask=None, spent=None, size=None):
    facts = [("plan_bad", {"word": word})]
    if spent is not None:
        facts.append(("spent", {"a": str(spent[0]), "b": str(spent[1])}))
    if ask is not None:
        facts.append(("plan_ask", {"type": ask["type"], "cmd": _command_part(ask)}))
    if protected is not None:
        facts.append(("plan_protected", {"task": str(protected["task"]), "entry": protected["entry"]}))
    if context is not None:
        facts.append(("plan_context", {"entry": str(context["entry"]), "task": str(context["task"]), "why": context["why"]}))
    if size is not None:
        facts.append(("plan_size", {"task": str(size["task"]), "total": str(size["total_kb"]),
                                    "limit": str(size["limit_kb"])}))
    return _entry(when, f"Goal {_gid(goal)} plan refused (reason {_need(_WORD_RX, word)}), guide {_need(_NAME_RX, agent)}",
                  facts, "nothing")


def accepted_items(accepted, goal_budget=None):
    """`T-01 182, T-03 95; goal budget 402`: what was taken from the proposal (W54), or None when nothing was."""
    parts = ", ".join(f"{_tid(t)} {_need(_N, str(n))}" for t, n in accepted)
    if goal_budget is not None:
        g = f"goal budget {_need(_N, str(goal_budget))}"
        parts = f"{parts}; {g}" if parts else g
    return parts or None


def plan_approved_entry(when, goal, kept, dropped, builder, tester, guide, goal_budget, accepted=None):
    facts = [("roles", {})] + ([("proposed", {"items": accepted})] if accepted else [])
    return _entry(when, f"Goal {_gid(goal)} plan approved: kept {_list(kept)}, dropped {_list(dropped)}, builder "
                        f"{_need(_NAME_RX, builder)}, tester {_need(_NAME_RX, tester)}, guide {_need(_NAME_RX, guide)}, "
                        f"goal budget {_need(_N, str(goal_budget))} UU", facts, "text")


def approval_requested_entry(when, goal, task, reason, deadline):
    _need(_DT_RX, deadline)
    if task:
        s = (f"Approval requested: task {_tid(task)} of goal {_gid(goal)} needs the owner (reason "
             f"{_need(_REASON_RX, reason)}), deadline {deadline} UTC")
    else:
        s = f"Approval requested: plan of goal {_gid(goal)} waits for the owner, deadline {deadline} UTC"
    return _entry(when, s, [("queue", {}), ("default_no", {})], "nothing")


def approval_renewed_entry(when, goal, task, reason, deadline):
    """Q-1437: the one renewal of an ask nobody answered in shadow mode (a new deadline, the same task, the same reason)."""
    _need(_DT_RX, deadline)
    return _entry(when, f"Approval renewed: task {_tid(task)} of goal {_gid(goal)} needs the owner (reason "
                        f"{_need(_REASON_RX, reason)}), deadline {deadline} UTC", [("queue", {}), ("default_no", {})], "nothing")


def approval_answered_entry(when, goal, task, answer):
    if answer not in ("yes", "no"):
        raise ValueError("answer")
    what = f"task {_tid(task)} of goal {_gid(goal)}" if task else f"plan of goal {_gid(goal)}"
    return _entry(when, f"Approval answered: {what}, answer {answer}", [("none", {})], "nothing")


def approval_denied_entry(when, goal, task, deadline):
    what = f"task {_tid(task)} of goal {_gid(goal)}" if task else f"plan of goal {_gid(goal)}"
    return _entry(when, f"Approval denied: {what} (timed out), deadline {_need(_DT_RX, deadline)} UTC",
                  [("row_closed", {}), ("default_no", {})], "nothing")


def goal_stopped_entry(when, goal, reason):
    if reason not in GOAL_STOP_REASONS:
        raise ValueError("reason")
    return _entry(when, f"Goal {_gid(goal)} stopped (reason {reason})", [("none", {})], "text")


def worktree_entry(when, goal, task, action, base=None, how=None):
    g = _gid(goal)
    if action == "made":
        base = _need(_HEX_RX, base)
        if task:
            s = f"Goal {g} task {_tid(task)}: worktree made, base {base}, branch {gp.branch_name(g, task)}"
            facts = [("main_ok", {}), ("no_leftover", {}), ("clean_base", {}), ("gate_ok", {})]
        else:
            s, facts = f"Goal {g} plan worktree made, base {base}", [("main_ok", {}), ("clean_base", {})]
        return _entry(when, s, facts, "wt")
    if action == "removed":
        if task:
            if how not in ("observed", "declared"):
                raise ValueError("how")
            return _entry(when, f"Goal {g} task {_tid(task)}: worktree removed after merged ({how})",
                          [("wt_clean", {}), ("wt_removed", {}), ("branch_kept", {"branch": gp.branch_name(g, task)})],
                          "nodelete")
        return _entry(when, f"Goal {g} plan worktree removed", [("wt_clean", {}), ("wt_removed", {})], "nodelete")
    raise ValueError("action")


def counts_entry(when, goal, task, no, ask, guard):
    """W78 5(g): one entry per task end, with three numbers and nothing else. Never a word, a path or a rule id."""
    return _entry(when, f"Goal {_gid(goal)} task {_tid(task)}: counts",
                  [("counted", {"no": str(no), "ask": str(ask), "guard": str(guard)})], "counts")


def repair_entry(when, goal, task, file_pos, log_pos):
    """G-0711e (guide G-0403 ask 1): one line for each repair of a task file that is ahead of the logbook. It names the task, the position
    (`seq`) of the file, the position of the logbook and the side that won (always the logbook, W9.R13.5). The state of the task is not changed by it."""
    return _entry(when, f"Goal {_gid(goal)} task {_tid(task)}: repair, file position {_need(_N, str(file_pos))}, logbook position "
                        f"{_need(_N, str(log_pos))}, logbook won", [("none", {})], "nothing")


def repairs_logged(root):
    """G-0711e: how many repair lines (`repair_entry`) the logbook holds. The slice end line `Repairs: N` is the growth of this count over a
    slice, as `Same platform votes` counts its lines. Reads only; never raises (an unreadable logbook counts none)."""
    try:
        return sum(1 for e in logbook.read_checked(root)
                   if getattr(e, "source", None) == SOURCE and _REPAIR_RX.fullmatch(e.added))
    except Exception:  # noqa: BLE001
        return 0


def docs_entry(when, status_parts, limits_parts):
    return _entry(when, f"Docs built: {_need(_N, str(status_parts))} status parts, {_need(_N, str(limits_parts))} limits parts",
                  [("none", {})], "nothing")


_G, _T, _NM = f"(?P<goal>{_ID['g']})", f"(?P<task>{_ID['t']})", _NAME_RX
_SHAPES = (
    ("state", re.compile(
        rf"Goal {_G} task {_T}: (?P<old>{_STATE_RX}) to (?P<new>{_STATE_RX}) \(reason (?P<reason>{_REASON_RX})\)"
        rf"(?:, role (?P<role>{_ROLE_RX}), agent (?P<agent>{_NM}))?(?:, cap (?P<cap_uu>{_N}) UU)?"
        rf"(?:, branch (?P<branch>{_BRANCH_RX}), tip (?P<tip>{_HEX_RX}))?(?:, base (?P<base>{_HEX_RX}))?"
        rf"(?:, commit (?P<commit>{_HEX_RX}))?"
        rf"(?:, (?:claimed by (?P<by>owner|panel): |chat yes by (?P<by2>owner|panel), words )\"(?P<words>[^\x00-\x1f\x7f]{{1,200}})\")?"
        rf"(?P<fix>{re.escape(FIX_MARK)})?")),
    ("started", re.compile(rf"Goal {_G} started: goal text (?P<length>{_N}) characters sha256 (?P<h8>{_H8_RX}), guide "
                           rf"(?P<guide>{_NM}), plan budget (?P<plan_uu>{_N}) UU")),
    ("planned", re.compile(rf"Goal {_G} planned by agent (?P<agent>{_NM}): (?P<packets>{_N}) packets, (?P<minutes>{_N}) "
                           rf"minutes, goal text (?P<length>{_N}) characters sha256 (?P<h8>{_H8_RX})")),
    ("plan_refused", re.compile(rf"Goal {_G} plan refused \(reason (?P<word>{_WORD_RX})\), guide (?P<agent>{_NM})")),
    ("plan_accepted", re.compile(rf"Goal {_G} kept plan accepted: cost (?P<cost>{_N}) UU, old plan budget (?P<old>{_N}) UU")),
    ("plan_approved", re.compile(
        rf"Goal {_G} plan approved: kept (?P<kept>T-\d{{2}}(?:,T-\d{{2}})*), dropped "
        rf"(?P<dropped>none|T-\d{{2}}(?:,T-\d{{2}})*), builder (?P<builder>{_NM}), tester (?P<tester>{_NM}), guide "
        rf"(?P<guide>{_NM}), goal budget (?P<budget>{_N}) UU")),
    ("approval_requested", re.compile(
        rf"Approval requested: task {_T} of goal {_G} needs the owner \(reason (?P<reason>{_REASON_RX})\), deadline "
        rf"(?P<deadline>{_DT_RX}) UTC")),
    ("approval_requested", re.compile(
        rf"Approval requested: plan of goal {_G} waits for the owner, deadline (?P<deadline>{_DT_RX}) UTC")),
    ("approval_renewed", re.compile(
        rf"Approval renewed: task {_T} of goal {_G} needs the owner \(reason (?P<reason>{_REASON_RX})\), deadline "
        rf"(?P<deadline>{_DT_RX}) UTC")),
    ("approval_answered", re.compile(rf"Approval answered: task {_T} of goal {_G}, answer (?P<answer>yes|no)")),
    ("approval_answered", re.compile(rf"Approval answered: plan of goal {_G}, answer (?P<answer>yes|no)")),
    ("approval_denied", re.compile(
        rf"Approval denied: task {_T} of goal {_G} \(timed out\), deadline (?P<deadline>{_DT_RX}) UTC")),
    ("approval_denied", re.compile(
        rf"Approval denied: plan of goal {_G} \(timed out\), deadline (?P<deadline>{_DT_RX}) UTC")),
    ("goal_stopped", re.compile(rf"Goal {_G} stopped \(reason (?P<reason>{'|'.join(GOAL_STOP_REASONS)})\)")),
    ("worktree", re.compile(rf"Goal {_G} task {_T}: worktree made, base (?P<base>{_HEX_RX}), branch (?P<branch>{_BRANCH_RX})")),
    ("worktree", re.compile(rf"Goal {_G} task {_T}: worktree removed after merged \((?P<how>observed|declared)\)")),
    ("worktree", re.compile(rf"Goal {_G} plan worktree made, base (?P<base>{_HEX_RX})")),
    ("worktree", re.compile(rf"Goal {_G} plan worktree removed")),
    ("docs_built", re.compile(rf"Docs built: (?P<status>{_N}) status parts, (?P<limits>{_N}) limits parts")),
    ("counts", re.compile(rf"Goal {_G} task {_T}: counts")),
    ("repair", re.compile(rf"Goal {_G} task {_T}: repair, file position (?P<file_pos>{_N}), logbook position (?P<log_pos>{_N}), "
                          rf"logbook won")),
)
_NOT_DONE_VALUES = set(NOT_DONE.values())
_REPAIR_RX = next(rx for kind, rx in _SHAPES if kind == "repair")


def parse_entry(entry):
    """The fields of one `umwayi goal` entry, or an EntryError. Strict: the added line, the checked sentences and the
    not-done sentence must each be one of the fixed shapes. The error never quotes the entry."""
    bad = EntryError("a umwayi goal entry is not one of the fixed shapes")
    if getattr(entry, "source", None) != SOURCE:
        raise bad
    for kind, rx in _SHAPES:
        m = rx.fullmatch(entry.added)
        if not m:
            continue
        d = m.groupdict()
        if d.get("by") is None and d.get("by2") is not None:  # G-0489: the old logbook words `chat yes by X, words "..."` stay readable
            d["by"] = d["by2"]
        d.pop("by2", None)
        if entry.not_done not in _NOT_DONE_VALUES:
            raise bad
        rec = SimpleNamespace(kind=kind, goal=d.get("goal"), task=d.get("task") or "", old=None, new=None, reason=None,
                              role=None, agent=None, cap_uu=None, branch=None, tip=None, base=None, commit=None,
                              deadline=None, answer=None, how=None, fields=d, facts=_parse_checked(entry.checked),
                              fix_try=d.get("fix") is not None)
        for k in ("old", "new", "reason", "role", "agent", "branch", "tip", "base", "commit", "deadline", "answer", "how"):
            if d.get(k) is not None:
                setattr(rec, k, d[k])
        if d.get("cap_uu") is not None:
            rec.cap_uu = int(d["cap_uu"])
        if kind == "state":
            move_ok = fix_move_ok(rec.old, rec.new) if rec.fix_try else gp.can_move(rec.old, rec.new)
            if not move_ok or rec.reason not in gp.REASONS[rec.new]:
                raise bad
        if kind == "state" and (rec.branch is not None) != (rec.tip is not None):
            raise bad
        if kind in ("approval_requested", "approval_renewed", "approval_answered", "approval_denied"):
            rec.is_plan = not rec.task
        return rec
    raise bad


# ------------------------------------------------------------------------------------------------ the derived state


class TaskView:
    def __init__(self, tid):
        self.id, self.state, self.reason, self.prev, self.seq = tid, "queued", "approved", None, 0
        self.role = self.agent = self.base = self.branch = self.tip = self.commit = self.deadline = None
        self.renewed = False  # Q-1437: the ask was renewed once (reset by a new ask or its end)
        self.cause = None  # W55a: the cause word of the last state entry, when it named one
        self.blocked = None  # W56: the fixed words of the block named by the last state entry, when it named one


class GoalView:
    def __init__(self, gid):
        self.id, self.planned, self.refused, self.approved = gid, False, None, False
        self.kept, self.dropped, self.builder, self.tester, self.guide = (), (), None, None, None
        self.goal_budget, self.stopped, self.plan_deadline, self.tasks = None, None, None, {}


def parse_entries(entries):
    """Derive every goal from the `umwayi goal` entries (oldest first), strictly. Entries of other sources are ignored.
    A shape that is not one of the fixed ones, or a sequence the state table does not allow, is an EntryError."""
    goals = {}
    bad = EntryError("a umwayi goal entry does not follow the entries before it")

    def need(rec):
        v = goals.get(rec.goal)
        if v is None:
            raise bad
        return v

    for e in entries:
        if getattr(e, "source", None) != SOURCE:
            continue
        r = parse_entry(e)
        k = r.kind
        if k == "docs_built":
            continue
        if k == "started":
            if r.goal in goals:
                raise bad
            goals[r.goal] = GoalView(r.goal)
            continue
        v = need(r)
        if k == "planned":
            if v.planned or v.refused:
                raise bad
            v.planned = True
        elif k == "plan_refused":
            if v.planned or v.refused:
                raise bad
            v.refused = r.fields["word"]
        elif k == "plan_accepted":
            if v.planned or not v.refused or v.approved or v.stopped:
                raise bad
            v.planned = True
        elif k == "plan_approved":
            if not v.planned or v.approved:
                raise bad
            kept = tuple(r.fields["kept"].split(","))
            dropped = () if r.fields["dropped"] == "none" else tuple(r.fields["dropped"].split(","))
            if len(set(kept)) != len(kept) or set(kept) & set(dropped):
                raise bad
            v.approved, v.kept, v.dropped = True, kept, dropped
            v.builder, v.tester, v.guide, v.goal_budget = r.fields["builder"], r.fields["tester"], r.fields["guide"], int(
                r.fields["budget"])
            v.tasks = {t: TaskView(t) for t in kept}
        elif k == "goal_stopped":
            v.stopped = r.reason
        elif k == "state":
            t = v.tasks.get(r.task)
            if t is None or t.state != r.old:
                raise bad
            t.prev, t.state, t.reason, t.seq = r.old, r.new, r.reason, t.seq + 1
            if (r.old, r.new) == ("needs owner", "merged"):
                t.deadline = None  # Q-0446: the merge ended the ask; no answer entry follows
            t.cause = next((d["word"] for name, d in r.facts if name == "cause"), None)
            t.blocked = next((_blocked_of_fact(d) for name, d in r.facts if name == "blocked"), None)
            for a in ("role", "agent", "base", "branch", "tip", "commit"):
                if getattr(r, a) is not None:
                    setattr(t, a, getattr(r, a))
        elif k in ("worktree", "counts", "repair"):
            if r.task and r.task not in v.tasks:
                raise bad
        elif k == "approval_requested":
            if r.is_plan:
                if not v.planned or v.approved or v.stopped:
                    raise bad
                v.plan_deadline = r.deadline
            else:
                t = v.tasks.get(r.task)
                if t is None or t.state in ("merged", "failed", "stopped"):
                    raise bad
                t.deadline, t.renewed = r.deadline, False
        elif k == "approval_renewed":
            t = v.tasks.get(r.task)
            if t is None or t.state != "needs owner" or t.deadline is None or t.renewed or t.reason != r.reason:
                raise bad  # Q-1437: once per ask, and only an ask that waits
            t.deadline, t.renewed = r.deadline, True
        else:  # answered or denied
            if r.is_plan:
                if v.plan_deadline is None:
                    raise bad
                v.plan_deadline = None
            else:
                t = v.tasks.get(r.task)
                if t is None or t.deadline is None:
                    raise bad
                t.deadline, t.renewed = None, False
    return goals


def view(root):
    """The goals as the logbook says (a tamper checked read). The files may be behind; this is the truth."""
    return parse_entries(logbook.read_checked(root))


def planner_of(root, goal):
    """G-0538: the agent that really made the plan of a goal, from its `planned by agent` logbook entry (the newest one), or None
    when it cannot be read. `goal.json` keeps the guide the goal started with; a guide swapped at its usage limit (G-0532) plans on
    as another agent, and only this entry names it. Read only; never raises."""
    try:
        found = None
        for e in logbook.read_checked(root):
            if getattr(e, "source", None) != SOURCE:
                continue
            r = parse_entry(e)
            if r.kind == "planned" and r.goal == goal and r.agent:
                found = r.agent
        return found
    except Exception:  # noqa: BLE001  a record that cannot be read names nobody
        return None


def stale_work_stop(root, goal, task):
    """G-0091: True when the last time this task left `running` it was for `needs owner (stale)`, and that run was not a
    fix try. A stop of a queued task after it changes no work, so it does not count. Read from the logbook."""
    fix = last = False
    for e in logbook.read_checked(root):
        if getattr(e, "source", None) != SOURCE:
            continue
        r = parse_entry(e)
        if r.kind != "state" or (r.goal, r.task) != (goal, task):
            continue
        if r.new == "running":
            fix, last = r.fix_try, False
        elif r.old == "running":
            last = (r.new, r.reason) == ("needs owner", "stale") and not fix
    return last


# ------------------------------------------------------------------------------------------------ the write order

# W9.R13.1. The order of a change: (0) the queue row, (1) the logbook and the folder are writable, (2) the logbook entry,
# (3) the state file, (4) the event. The entry is the change; the files follow it. `tidy` closes a queue row afterwards.
STEP_ORDER = ("queue", "check", "probe", "entry", "file", "event", "tidy")
STEP_NO = {"queue": 0, "check": 1, "probe": 1, "entry": 2, "file": 3, "event": 4, "tidy": 5}


def _queue_row(root, title, recommendation, when):
    row, _added = taskqueue.add_once(root, "decision", title, recommendation, when)
    return row.id


BUSY_TRIES = 6  # G-0694e (S3-08): a write that finds the logbook lock held by another lane (3 s each) tries again this many times
BUSY_PAUSE_S = 0.5
_pause = time.sleep


def _when_busy(fn, *args):
    """G-0694e (S3-08, e2e35 lines 1395, 1469: "umwayi could not write its record" at the start of two fix tries, no cause): the logbook lock is held by
    another lane for the length of its write, and `logbook.LogbookBusy` ends a wait of 3 s. That is a lock that clears by itself, not a record that
    cannot be written, as a database client tries again on a busy lock. `LogbookBusy` is raised before anything is written, so a new try never writes
    twice. Any other failure goes up at once."""
    for n in range(BUSY_TRIES):
        try:
            return fn(*args)
        except logbook.LogbookBusy:
            if n + 1 == BUSY_TRIES:
                raise
            _pause(BUSY_PAUSE_S)


def _cause_of(step, exc):
    """G-0694e: the words of what failed: the step and the class of the error, and for a file error the file's name (no folder, no OS message)."""
    name = getattr(exc, "filename", None)
    tail = f" ({os.path.basename(str(name))})" if name else ""
    return f"{step}: {type(exc).__name__}{tail}" + (f", {exc.cause}" if getattr(exc, "cause", "") and not tail else "")


def _check_logbook(root, when):
    _when_busy(logbook.check_writable, root, when)


def _probe(writer):
    writer.probe()


def _append_entry(root, entry):
    _when_busy(logbook.append, root, entry)


def _append_event(writer, kind, data):
    writer.append(kind, data)


def _close_row(root, row_id, text, when):
    """Answer and close an open queue row with the functions the command line uses. A row already closed is left."""
    rows = [r for r in taskqueue.list_rows(root) if r.id == row_id and r.status == "open"]
    if rows:
        taskqueue.answer(root, row_id, text, when, revisit_if="none")
        taskqueue.close(root, row_id, when)


def _run_step(step, fn, *args, **kwargs):
    """Run one step. Any failure is a RecordFailed with the step number; nothing quotes the cause."""
    try:
        return fn(*args, **kwargs)
    except Exception as e:  # noqa: BLE001
        raise RecordFailed(STEP_NO[step], _cause_of(step, e)) from None


def _commit(root, when, now, probe_path, entries, files, queue=None, event=None, tidy=None):
    """One change in the fixed order. `files(ctx)` gives the (path, bytes) pairs once the queue row is known."""
    ctx = {"row": None}
    box = {}

    def writer():
        if "w" not in box:
            box["w"] = goallog.Writer(probe_path, lambda: now).open()
        return box["w"]

    def do_queue():
        if queue:
            ctx["row"] = _queue_row(root, queue[0], queue[1], when)

    def do_entries():
        for e in entries:
            _append_entry(root, e)

    def do_files():
        for path, data in files(ctx):
            _write_file(path, data)

    def do_event():
        if event:
            _append_event(writer(), *event)

    def do_tidy():
        if tidy:
            tidy(ctx)

    steps = {"queue": do_queue, "check": lambda: _check_logbook(root, when), "probe": lambda: _probe(writer()),
             "entry": do_entries, "file": do_files, "event": do_event, "tidy": do_tidy}
    for name in STEP_ORDER:
        _run_step(name, steps[name])
    return ctx


def _dt(epoch):
    return datetime.fromtimestamp(int(epoch), timezone.utc).strftime("%Y-%m-%d %H:%M")


def _dt_epoch(text):
    return int(datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp())


def _stamp(now):
    return int(now)


def _row_title(goal, task, reason):
    if task:
        return f"Goal {goal} task {task} needs you ({reason})"
    return f"Goal {goal} has a plan that waits for you"


def _row_recommendation(task):
    what = "umwayi goal answer" if task else "umwayi goal approve"
    return (f"Use {what}. Answering this queue item starts nothing. Silence past the deadline means No.")


def _task_obj(packet, goal, state, reason, seq, dropped=False, approval=None, roles=None):
    p = packet.to_dict()
    obj = {"version": 1, "id": packet.id, "state": state, "reason": reason, "seq": seq, "dropped": dropped, "packet": p,
           "sha256": packet.sha256(), "approval": approval, "base": "", "branch": "", "tip": "", "commit": "",
           "spent_uu": 0}
    if roles:
        obj[ROLES_KEY] = _check_roles({k: roles[k] for k in ROLE_FIELDS})
    return obj


# ------------------------------------------------------------------------------------------------ goal lifecycle


def _need_text(text):
    if not (isinstance(text, str) and 10 <= len(text) <= MAX_TEXT and text.isprintable()):
        raise GoalError("the goal text must be 10 to 1000 printable characters")
    return text


def _hours(v, what):
    if not (isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 168):
        raise GoalError(f"{what} must be a whole number of hours from 1 to 168")
    return v


def start_goal(root, text, guide, plan_budget_uu, *, when, now, plan_hours=168, wait_hours=24, guide_model="",
               guide_effort=""):
    """Make the goal folder and goal.json, then write the `started` entry (the file first: a folder without an entry is
    harmless and its id is never reused). Returns the goal id."""
    _need_text(text)
    if not (isinstance(guide, str) and _NAME.fullmatch(guide)):
        raise GoalError("the guide must be an agent name")
    if not (isinstance(plan_budget_uu, int) and not isinstance(plan_budget_uu, bool) and plan_budget_uu >= 1):
        raise GoalError("the plan budget must be a whole number of UU, at least 1")
    _hours(plan_hours, "--plan-hours")
    _hours(wait_hours, "--wait-hours")
    goals_dir(root)  # refuses a link before anything is made
    goal = next_goal_id(root)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    obj = {"version": 1, "goal": goal, "text": text, "length": len(text), "text_sha256": digest, "created": int(now),
           "guide": guide, "guide_model": guide_model, "guide_effort": guide_effort, "plan_budget_uu": plan_budget_uu,
           "plan_hours": plan_hours, "wait_hours": wait_hours, "plan": None, "approved": False, "builder": "",
           "tester": "", "goal_budget_uu": 0, "tester_model": "", "tester_effort": "", "stopped": None, "refused": None}
    _run_step("check", _check_logbook, root, when)

    def make():
        d = goal_dir(root, goal, create=True)
        _write_file(d / "goal.json", _dump(obj, MAX_GOAL_FILE))

    _run_step("file", make)
    _run_step("entry", _append_entry, root, started_entry(when, goal, len(text), digest[:8], guide, plan_budget_uu))
    return goal


def _goal_events(root, goal):
    return goal_dir(root, goal) / "goal.events.jsonl"


def record_plan(root, goal, packets, agent, *, when, now, plan_spent_uu=None):
    """The plan is a proposal: plan.json, the `planned` entry, the approval request (7 days) and one queue row."""
    g = read_goal(root, goal)
    if g["plan"] is not None or g["stopped"] or g["refused"]:
        raise GoalError("this goal already has a plan, or it was stopped")
    plan = {"asked": int(now), "deadline": int(now) + g["plan_hours"] * 3600, "row": None, "answer": None}
    dump = _dump({"tasks": [p.to_dict() for p in packets]}, MAX_TASK_FILE)
    _run_step("file", _write_file, goal_dir(root, goal) / "plan.json", dump)
    minutes = sum(p.size for p in packets)
    entries = [planned_entry(when, goal, agent, len(packets), minutes, g["length"], g["text_sha256"][:8]),
               approval_requested_entry(when, goal, "", None, _dt(plan["deadline"]))]

    def files(ctx):
        plan["row"] = ctx["row"]
        return [(goal_dir(root, goal) / "goal.json", _dump(dict(_with_plan_spent(g, plan_spent_uu), plan=plan), MAX_GOAL_FILE))]

    _commit(root, when, now, _goal_events(root, goal), entries, files, queue=(_row_title(goal, "", None), _row_recommendation("")))


def refuse_plan(root, goal, agent, word, *, when, now, plan_spent_uu=None, context=None, protected=None, ask=None,
               kept=None, size=None, shape=None, exit_code=None, requests=None, max_turns=None, last=None):
    """A plan that failed a check: the goal stays in `plan` with no packets and the word is recorded (W9.R5.2). For a
    refused context entry, `context` ({"task", "entry", "why"}, W55b) says where and why, never the path. For a plan
    refused as builder, `ask` ({"type"} and maybe "command", G-0095) names the last Ask me first of the guide run,
    `exit_code` its exit code, `requests` how many requests its run made, and `max_turns` (True) that the requests
    equal the guide agent's `max_turns` (muse try 6, fix 3, Q-0655). For a plan refused as budget with a valid plan,
    `kept` holds its packets and they are kept as plan.kept.json. For a task whose context is over the size limit,
    `size` ({"task", "total_kb", "limit_kb"}) says which and by how much."""
    g = read_goal(root, goal)
    if g["plan"] is not None or g["refused"] or g["stopped"]:
        raise GoalError("this goal already has a plan, or it was stopped")
    new = dict(_with_plan_spent(g, plan_spent_uu), refused=word)
    if context is not None:
        if word != "context":
            raise GoalError("only a plan refused for a context entry names one")
        new[REFUSED_CONTEXT_KEY] = dict(_check_refused_context(context))
    if size is not None:
        if word != "context":
            raise GoalError("only a plan refused for its context names a size")
        new[REFUSED_SIZE_KEY] = dict(_check_refused_size(size))
    if protected is not None:
        if word != "protected":
            raise GoalError("only a plan refused as protected names one")
        new[REFUSED_PROTECTED_KEY] = dict(_check_refused_protected(protected))
    if shape is not None:
        if word != shape.get("rule"):
            raise GoalError("only a plan refused for a task's shape names the rule")
        new[REFUSED_SHAPE_KEY] = dict(_check_refused_shape(shape))
    if ask is not None:
        if word != "builder":
            raise GoalError("only a plan refused as builder names an Ask me first")
        new[REFUSED_ASK_KEY] = dict(_check_refused_ask(ask))
    if exit_code is not None:
        if word != "builder":
            raise GoalError("only a plan refused as builder names an exit code")
        new[REFUSED_EXIT_KEY] = _check_refused_exit(exit_code)
    if requests is not None:
        if word != "builder":
            raise GoalError("only a plan refused as builder names requests")
        new[REFUSED_REQUESTS_KEY] = _check_refused_requests(requests)
    if max_turns is not None:
        if word != "builder":
            raise GoalError("only a plan refused as builder names max_turns")
        new[REFUSED_MAX_TURNS_KEY] = _check_refused_max_turns(max_turns)
    if last is not None:
        if word != "builder":
            raise GoalError("only a plan refused as builder names its last line")
        new[REFUSED_LAST_KEY] = _check_refused_last(last)
    kept_dump = None
    if kept is not None:
        if word != "budget":
            raise GoalError("only a plan refused for its spend keeps its plan")
        try:
            kept_dump = _dump({"tasks": [p.to_dict() for p in kept]}, MAX_TASK_FILE)
        except (AttributeError, ValueError) as e:
            raise pattern_error(f"the kept plan does not fit its file ({type(e).__name__})", goal) from None
    spent = None
    if word == "budget" and isinstance(plan_spent_uu, int) and not isinstance(plan_spent_uu, bool) \
            and isinstance(g["plan_budget_uu"], int):
        spent = (plan_spent_uu, g["plan_budget_uu"])
    try:
        entry = plan_refused_entry(when, goal, agent, word, context, protected, ask, spent, size)
    except ValueError as e:
        raise pattern_error(e, goal) from None

    def files(ctx):
        out = [(goal_dir(root, goal) / "goal.json", _dump(new, MAX_GOAL_FILE))]
        if kept_dump is not None:
            out.append((goal_dir(root, goal) / KEPT_PLAN_REL, kept_dump))
        return out

    _commit(root, when, now, _goal_events(root, goal), [entry], files)


def accept_kept_plan(root, goal, *, when, now):
    """The owner takes a kept over budget plan at its cost: plan.json is made from plan.kept.json, the plan budget
    becomes the measured cost, the refusal is cleared and the plan waits for approval with one queue row."""
    g = read_goal(root, goal)
    if g.get("refused") != "budget" or g["plan"] is not None or g.get("approved") or g.get("stopped"):
        raise GoalError("this goal has no kept plan that waits for the owner")
    cost = g.get(PLAN_SPENT_KEY)
    old = g.get("plan_budget_uu")
    if not (isinstance(cost, int) and not isinstance(cost, bool) and cost >= 0):
        raise GoalError("this goal has no kept plan that waits for the owner")
    if not (isinstance(old, int) and not isinstance(old, bool) and old >= 1):
        raise GoalError("this goal has no kept plan that waits for the owner")
    raw = _read_json(goal_dir(root, goal) / KEPT_PLAN_REL, MAX_TASK_FILE, "plan")
    try:
        packets = [gp.packet_from_dict(t) for t in raw["tasks"]]
    except (KeyError, TypeError, ValueError):
        raise GoalError("the kept plan file has the wrong shape") from None
    if not packets:
        raise GoalError("the kept plan file has the wrong shape")
    plan = {"asked": int(now), "deadline": int(now) + g["plan_hours"] * 3600, "row": None, "answer": None}
    dump = _dump({"tasks": [p.to_dict() for p in packets]}, MAX_TASK_FILE)
    entries = [plan_accepted_entry(when, goal, cost, old),
               approval_requested_entry(when, goal, "", None, _dt(plan["deadline"]))]

    def files(ctx):
        plan["row"] = ctx["row"]
        return [(goal_dir(root, goal) / "goal.json",
                 _dump(dict(g, refused=None, plan_budget_uu=cost, plan=plan), MAX_GOAL_FILE)),
                (goal_dir(root, goal) / "plan.json", dump)]

    _commit(root, when, now, _goal_events(root, goal), entries, files,
            queue=(_row_title(goal, "", None), _row_recommendation("")))


def _timed_out():
    return GoalError("this approval timed out and was denied")


def _deny_plan(root, goal, g, when, now):
    plan = dict(g["plan"], answer="no")
    entries = [approval_denied_entry(when, goal, "", _dt(plan["deadline"])), goal_stopped_entry(when, goal, "unanswered")]
    _commit(root, when, now, _goal_events(root, goal), entries,
            lambda ctx: [(goal_dir(root, goal) / "goal.json", _dump(dict(g, plan=plan, stopped="unanswered"), MAX_GOAL_FILE))],
            tidy=lambda ctx: _close_row(root, plan["row"], "No: timed out", when) if plan["row"] else None)


def approve_plan(root, goal, *, builder, tester, guide, model, effort, task_budget_uu, goal_budget_uu, budgets=None,
                 keep=None, tester_model="", tester_effort="", per_day=500, when, now, accepted=None, turns=None,
                 pr_mode="task"):
    """The owner's approval of the plan (the caller checked the terminal). Fills the packets, queues the kept tasks.

    `turns` (the helpers take turns for each task): {task id: {builder, tester, model, effort, tester_model,
    tester_effort}} for the kept tasks whose builder and tester are not the goal's. Such a task keeps them in its own
    file (`ROLES_KEY`) and its packet takes that builder's model and effort."""
    g = read_goal(root, goal)
    if pr_mode not in PR_MODES:
        raise GoalError("the publish mode is task or goal")
    plan = g["plan"]
    if plan is None or g["approved"] or g["stopped"]:
        raise GoalError("this goal has no plan that waits for approval")
    if plan_now(root, g, now) >= plan["deadline"]:
        _deny_plan(root, goal, g, when, now)
        raise _timed_out()
    if not gp.roles_ok(guide, builder, tester) or guide != g["guide"]:
        raise GoalError("the tester and the guide must differ from the builder, and the guide is the one chosen at start")
    raw = _read_json(goal_dir(root, goal) / "plan.json", MAX_TASK_FILE, "plan")
    try:
        proposed = [gp.packet_from_dict(t) for t in raw["tasks"]]
    except (KeyError, TypeError, ValueError):
        raise GoalError("the plan file has the wrong shape") from None
    ids = [p.id for p in proposed]
    kept_ids = ids if keep is None else list(keep)
    if not kept_ids or any(k not in ids for k in kept_ids) or len(set(kept_ids)) != len(kept_ids):
        raise GoalError("--keep must name tasks of the plan")
    kept_ids = [i for i in ids if i in kept_ids]
    dropped_ids = [i for i in ids if i not in kept_ids]
    per_task = {i: (budgets or {}).get(i, task_budget_uu) for i in kept_ids}
    if goalbudget.approval_problem(per_task, goal_budget_uu, per_day):
        raise GoalError("every task needs a budget from 1 UU to the day limit, and the goal budget must cover them")
    turns = dict(turns or {})
    for i, turn in turns.items():
        if i not in kept_ids or not gp.roles_ok(guide, turn.get("builder"), turn.get("tester")):
            raise GoalError("a turn must name a kept task, and its tester and the guide must differ from its builder")
    filled = {}
    for p in proposed:
        if p.id in kept_ids:
            words = turns.get(p.id) or {"model": model, "effort": effort}
            try:
                filled[p.id] = gp.fill_packet(p, goal, words["model"], words["effort"], per_task[p.id], per_day)
            except (ValueError, KeyError):
                raise GoalError("the model, the effort or a budget is not allowed") from None
        else:
            filled[p.id] = p
    base = goal_dir(root, goal)
    _run_step("check", _check_logbook, root, when)

    def prefile():
        for i in ids:
            drop = i in dropped_ids
            _write_file(base / f"{i}.json", _dump(_task_obj(filled[i], goal, "dropped" if drop else "plan", "", 0, drop,
                                                            roles=None if drop else turns.get(i)), MAX_TASK_FILE))

    _run_step("file", prefile)
    entries = [approval_answered_entry(when, goal, "", "yes"),
               plan_approved_entry(when, goal, kept_ids, dropped_ids, builder, tester, guide, goal_budget_uu, accepted)]

    def files(ctx):
        out = [(base / f"{i}.json", _dump(_task_obj(filled[i], goal, "queued", "approved", 0, roles=turns.get(i)), MAX_TASK_FILE))
               for i in kept_ids]
        new = dict(g, plan=dict(plan, answer="yes"), approved=True, builder=builder, tester=tester, goal_budget_uu=goal_budget_uu,
                   tester_model=tester_model, tester_effort=tester_effort)
        if pr_mode != "task":  # step 18: a combined goal's record says `pr: goal`; task mode keeps the old shape
            new = dict(new, **{PR_MODE_KEY: pr_mode})
        return out + [(base / "goal.json", _dump(new, MAX_GOAL_FILE))]

    _commit(root, when, now, _goal_events(root, goal), entries, files,
            tidy=lambda ctx: _close_row(root, plan["row"], "Yes", when) if plan["row"] else None)


def logbook_task_state(root, goal, task):
    """Q-1988: the state the logbook last gave one task (the `new` of its newest state entry), or None when it has none.
    Reads the logbook only."""
    seen = None
    for e in logbook.read_checked(root):
        if getattr(e, "source", None) != SOURCE:
            continue
        r = parse_entry(e)
        if r.kind == "state" and (r.goal, r.task) == (goal, task):
            seen = r.new
    return seen


def change_state(root, goal, task, new, reason, *, when, now, role=None, agent=None, cap_uu=None, branch=None, tip=None,
                 base=None, commit=None, facts=None, not_done="text", spent_uu=None, pre=(), close_row=None, blocked=None,
                 recommendation=None, measured_uu=None, fix_try=False, error=None, by=None, words=None):
    """Move one task to a new state in the fixed write order (W9.R13.1). Raises GoalError for a move the table does not
    allow (nothing changed) and RecordFailed when a record write fails. Returns the new task object.

    W56: `blocked` (the fixed words of `block_words`) is kept in the task file of a task that needs the owner because
    the rules gate blocked its builder; any later move drops it. `recommendation` replaces the fixed text of the queue
    row of a move to `needs owner`.

    G-0047: `fix_try` (exactly True or False) is the fix try mark. Under it a move is allowed only when goalpacket
    FIX_TRANSITIONS lists it, and its state entry ends with `, fix try`. Without it the moves are those of TRANSITIONS.

    G-0073: `error` (the checker's error line of an invalid part file, or the publish test line of G-0087,
    `goallog.state_error`) goes into the state event only, never into the logbook entry or the task file."""
    if fix_try is not True and fix_try is not False:
        raise GoalError("the fix try mark must be True or False")
    if error is not None and not goallog.state_error(error):
        raise pattern_error("error line is not a checker line of the fixed shape", goal, task)
    g = read_goal(root, goal)
    t = read_task(root, goal, task)
    old = t["state"]
    seen = logbook_task_state(root, goal, task)
    if seen is not None and seen != old:  # Q-1988: a state entry that the logbook cannot follow would end every read of the goals
        raise LogMismatch(f"the task file of goal {goal} task {task} says {old}, the logbook says {seen}; nothing was written")
    move_ok = fix_move_ok(old, new) if fix_try else gp.can_move(old, new)
    if old not in gp.STATES or not move_ok or reason not in gp.REASONS.get(new, ()):
        raise GoalError("that move is not in the state table")
    if blocked is not None:
        if new != "needs owner":
            raise GoalError("only a task that needs the owner keeps a block")
        _check_blocked(blocked)
    if recommendation is not None and not (new == "needs owner" and isinstance(recommendation, str)
                                           and 1 <= len(recommendation) <= 400 and recommendation.isprintable()):
        raise pattern_error("recommendation must be one printable line of 1 to 400 characters", goal, task)
    try:
        state = state_entry(when, goal, task, old, new, reason, role=role, agent=agent, cap_uu=cap_uu, branch=branch, tip=tip,
                            base=base, commit=commit, facts=facts, not_done=not_done, fix_try=fix_try, by=by, words=words)
    except ValueError as e:
        raise pattern_error(e, goal, task) from None
    entries = list(pre)
    approval = None
    queue = None
    if new == "needs owner":
        deadline = int(now) + wait_hours_for(root, g) * 3600  # G-0687d: 2 h in shadow mode
        approval = {"kind": "needs-owner", "asked": int(now), "deadline": deadline, "row": None}
        entries.append(approval_requested_entry(when, goal, task, reason, _dt(deadline)))
        queue = (_row_title(goal, task, reason), recommendation or _row_recommendation(task))
    entries.append(state)
    obj = dict(t, state=new, reason=reason, seq=t["seq"] + 1, approval=approval)
    obj.pop(BLOCKED_KEY, None)
    if blocked is not None:
        obj[BLOCKED_KEY] = dict(blocked)
    for key, val in (("branch", branch), ("tip", tip), ("base", base), ("commit", commit)):
        if val is not None:
            obj[key] = val
    if spent_uu is not None:
        obj["spent_uu"] = spent_uu
    if measured_uu is not None:  # W54: a file fact like spent_uu, not in the entry
        try:
            obj[MEASURED_KEY] = dict(_check_measured(measured_uu))
        except GoalError as e:
            raise pattern_error(f"measured_uu: {e}", goal, task) from None

    def files(ctx):
        if approval is not None:
            approval["row"] = ctx["row"]
        return [(goal_dir(root, goal) / f"{task}.json", _dump(obj, MAX_TASK_FILE))]

    tidy = (lambda ctx: _close_row(root, close_row[0], close_row[1], when)) if close_row and close_row[0] else None
    path = events_path(root, goal, task)
    data = {"from": old, "to": new, "reason": reason, "recovered": False}
    if error is not None:
        data["error"] = error
    if by is not None:  # M0030: the chat yes, the same two values as the logbook entry
        data["by"] = by
        data["words"] = words
        data["claimed"] = f'claimed by {by}: "{words}"'  # G-0489: a claim of the caller, not a proof
    _commit(root, when, now, path, entries, files, queue=queue, event=("state", data), tidy=tidy)
    if new == "needs owner":
        from umwayi import gapfeed  # G-0495: a wait that is a gap becomes a queue task; late import, needsyou reads this module
        gapfeed.feed(root, goal, task, reason, facts, when)
    return obj


PANEL_GRACE_S = 6 * 3600  # G-0646: in shadow mode an ask nobody answered in 24 h goes to the panel for more time before it is denied; G-0686b (R2-06): 6 h (about 9 slices of ~40 min), not 24 h, so a wait that never clears ends


SHADOW_WAIT_HOURS = 2  # G-0687d (owner, chat 2026-12-26): in shadow mode no person answers, so an ask is due in 2 h, not the goal's 24 h (`--wait-hours` default)


def wait_hours_for(root, g) -> int:
    """G-0687d: the hours an ask of this goal may wait: the goal's `wait_hours`, but at most SHADOW_WAIT_HOURS in shadow mode. Never raises."""
    hours = g["wait_hours"]
    try:
        from umwayi import panelbackup
        if panelbackup.shadow_on(root):
            return min(hours, SHADOW_WAIT_HOURS)
    except Exception:  # noqa: BLE001  closed: the goal's own hours
        pass
    return hours


def grace_s(root) -> int:
    """G-0646 (R12): the extra seconds a task that needs an answer keeps after its deadline: the panel's day in shadow mode, else 0."""
    try:
        from umwayi import panelbackup
        return PANEL_GRACE_S if panelbackup.shadow_on(root) else 0
    except Exception:  # noqa: BLE001  closed: no grace
        return 0


def ask_now(root, goal, a, now):
    """G-0718c (E44-16): the clock an ask is judged by. In shadow mode, `now` less the time no slice ran since the ask began (`askclock`), so the
    wait and the panel's window are counted over the slices that ran. Outside shadow mode, and with no clock file, it is `now`. Never raises."""
    try:
        if not grace_s(root):
            return now
        start = a["deadline"] - wait_hours_for(root, read_goal(root, goal)) * 3600
        return askclock.ran_now(root, start, now)
    except Exception:  # noqa: BLE001  closed: the wall clock
        return now


def plan_now(root, g, now):
    """G-0718c (owner 2026-12-27): the same clock for the plan ask (`plan_hours`): in shadow mode `now` less the stops since the plan was asked.
    Else `now`. Never raises."""
    try:
        if not grace_s(root):
            return now
        return askclock.ran_now(root, g["plan"]["asked"], now)
    except Exception:  # noqa: BLE001  closed: the wall clock
        return now


def with_panel(root, now):
    """G-0646: [(goal, task)] of the tasks that need an answer, are past their 24 h and are in the panel's day. Reads only."""
    out = []
    if not grace_s(root):
        return out
    for goal in list_goals(root):
        for task in list_tasks(root, goal):
            t = read_task(root, goal, task)
            a = t["approval"]
            if t["state"] == "needs owner" and a and a["deadline"] <= ask_now(root, goal, a, now) < a["deadline"] + PANEL_GRACE_S:  # G-0718c
                out.append((goal, task))
    return out


def answer_approval(root, goal, task, answer, *, when, now, panel=False):
    """The owner's answer to a task that needs them (or `no` to a plan). Refused once the deadline has passed; the denial
    is then logged, once, and the answer is not accepted."""
    if answer not in ("yes", "no"):
        raise GoalError("the answer must be yes or no")
    if not task:
        g = read_goal(root, goal)
        if g["plan"] is None or g["approved"] or g["stopped"] or g["plan"]["answer"] is not None:
            raise GoalError("nothing waits for the owner here")
        if plan_now(root, g, now) >= g["plan"]["deadline"]:
            _deny_plan(root, goal, g, when, now)
            raise _timed_out()
        if answer == "yes":
            raise GoalError("approve the plan with umwayi goal approve")
        plan = dict(g["plan"], answer="no")
        _commit(root, when, now, _goal_events(root, goal),
                [approval_answered_entry(when, goal, "", "no"), goal_stopped_entry(when, goal, "owner")],
                lambda ctx: [(goal_dir(root, goal) / "goal.json", _dump(dict(g, plan=plan, stopped="owner"), MAX_GOAL_FILE))],
                tidy=lambda ctx: _close_row(root, plan["row"], "No", when) if plan["row"] else None)
        return
    t = read_task(root, goal, task)
    a = t["approval"]
    if t["state"] == "stopped" and t["reason"] == "unanswered":
        raise _timed_out()  # already denied and logged once
    if t["state"] != "needs owner" or not a:
        raise GoalError("nothing waits for the owner here")
    an = ask_now(root, goal, a, now)  # G-0718c (E44-16): the wait is counted over the slices that ran
    held = an >= a["deadline"] and _panel_holds(root, goal, task, t)  # G-0681c (RB-06): a wait the panel works on is not timed out
    if an >= a["deadline"] + (grace_s(root) if panel else 0) and not (held and panel):
        if an >= a["deadline"] + grace_s(root) and not held:  # G-0646: a person's late answer in the panel's day denies nothing
            if _expire_task(root, goal, task, a, when, now) == "denied":
                raise _timed_out()
            a = read_task(root, goal, task)["approval"]  # Q-1437: renewed once, so this answer goes to the renewed ask
        else:
            raise _timed_out()
    new, reason = ("queued", "answered") if answer == "yes" else ("stopped", "owner")
    change_state(root, goal, task, new, reason, when=when, now=now, pre=[approval_answered_entry(when, goal, task, answer)],
                 close_row=(a["row"], "Yes" if answer == "yes" else "No"))


def merged_while_waiting(root, goal, task, commit, *, when, now, by=None, words=None):
    """Q-0446: a task that needs the owner whose pull request was merged is merged. Seen live on 2026-12-14: G-0179 T-03
    waited for the owner (`fix_cap`) and T-04 (`ask`), their pull requests 401 and 403 were repaired and merged, and both
    tasks went on asking for an answer, which held the rest of the goal. The merge is the answer: one state entry
    (`declared`, the commit), the ask is dropped from the task file and its queue row is closed as "Merged". No
    `Approval answered` entry is written, because the owner did not answer. Raises GoalError for any other state."""
    t = read_task(root, goal, task)
    a = t["approval"]
    if t["state"] != "needs owner" or not a:
        raise GoalError("nothing waits for the owner here")
    return change_state(root, goal, task, "merged", "declared", when=when, now=now, commit=commit,
                        close_row=(a["row"], "Merged"), by=by, words=words)


def _expire_task(root, goal, task, a, when, now, notes=None):
    """Q-1437: an ask past its deadline and the panel's grace. In shadow mode it is renewed ONCE (a new deadline, one `Approval renewed`
    entry) so the panel answers it again; an ask already renewed ends in the denial. Returns `renewed` or `denied`. `notes` (a list) takes
    one named line per renewal and per terminal stop. Never renews outside shadow mode."""
    t = read_task(root, goal, task)
    if grace_s(root) and not a.get("renewed"):
        deadline = int(now) + wait_hours_for(root, read_goal(root, goal)) * 3600
        obj = dict(t, approval=dict(a, deadline=deadline, renewed=True))
        _commit(root, when, now, events_path(root, goal, task),
                [approval_renewed_entry(when, goal, task, t["reason"], _dt(deadline))],
                lambda ctx: [(goal_dir(root, goal) / f"{task}.json", _dump(obj, MAX_TASK_FILE))],
                event=("approval_renewed", {"kind": "needs-owner"}))
        if notes is not None:
            notes.append(RENEWED_LINE % (_gid(goal), _tid(task), wait_hours_for(root, read_goal(root, goal))))
        return "renewed"
    _deny_task(root, goal, task, a, when, now)
    if notes is not None and a.get("renewed"):
        notes.append(RENEWED_END_LINE % (_gid(goal), _tid(task)))
    return "denied"


# G-0717y (E44-16, e2e44: two asks stopped at `deadline_passed` in the same pass that told five others `it goes to the panel for 6 h more`): ONE rule, said the
# same way in every line: the wait, the panel's window, one renewal with the same two parts, then the stop. The age of the ask decides which step it is at.
ASK_RULE_WORDS = (f"The rule for every ask in shadow mode: it waits {SHADOW_WAIT_HOURS} h, then the panel has {PANEL_GRACE_S // 3600} h; it is then renewed once "
                  f"for {SHADOW_WAIT_HOURS} h with the same {PANEL_GRACE_S // 3600} h of panel time; only after that it stops (deadline_passed). "
                  "While its gap row is open or the panel works on it, it is not stopped.")
RENEWED_LINE = ("Ask renewed: goal %s task %s had no answer after its deadline and the panel's time, so the ask is renewed once for %s h "
                "(shadow mode); the panel answers it again. " + ASK_RULE_WORDS)
RENEWED_END_LINE = ("Ask ended: goal %s task %s was renewed once and still has no answer, so it stops (deadline_passed). "
                    "It had the wait and the panel's window twice. Goal creation replans from the gap row.")


def _deny_task(root, goal, task, a, when, now):
    change_state(root, goal, task, "stopped", "unanswered", when=when, now=now,
                 pre=[approval_denied_entry(when, goal, task, _dt(a["deadline"]))], close_row=(a["row"], "No: timed out"))
    try:  # G-0714b (Q-1625): the end of an ask is one open question for the owner; the denial stands and nothing is approved
        from umwayi import openq
        if (Path(root) / "queue.md").exists():
            openq.file_ask_ended(root, _gid(goal), _tid(task), "deadline_passed", str(when)[:10])
    except Exception:  # noqa: BLE001
        pass


def _panel_holds(root, goal, task, t) -> bool:
    """G-0681c (RB-06): in shadow mode a task whose wait the panel works on (its gap row is open, or it waits for a free row) is not denied by
    the 24 h timer: a denial would end work that only waits for a slot. Bounded by the rows' own rounds and passes (`gapfeed.panel_holds`).
    Never raises."""
    try:
        from umwayi import gapfeed
        return bool(grace_s(root)) and gapfeed.panel_holds(root, goal, task, t.get("reason"))
    except Exception:  # noqa: BLE001  closed: the old denial
        return False


def deny_expired(root, *, when, now, notes=None):
    """Every writing command begins here (W9.R9.5): each approval past its deadline is denied and logged, once, even if no
    process ran in between. Returns [(goal, task or "")]."""
    done = []
    for goal in list_goals(root):
        g = read_goal(root, goal)
        p = g["plan"]
        if p and p["answer"] is None and not g["approved"] and not g["stopped"] and plan_now(root, g, now) >= p["deadline"]:
            _deny_plan(root, goal, g, when, now)
            done.append((goal, ""))
        for task in list_tasks(root, goal):
            t = read_task(root, goal, task)
            a = t["approval"]
            if t["state"] == "needs owner" and a and ask_now(root, goal, a, now) >= a["deadline"] + grace_s(root) and not _panel_holds(root, goal, task, t):  # G-0646, G-0681c, G-0718c
                if _expire_task(root, goal, task, a, when, now, notes) == "denied":
                    done.append((goal, task))
    return done


def stop_goal(root, goal, reason, *, when, now, queued_too=False):
    """The goal-level stop (W9.R16). Idempotent: a stopped goal changes nothing. With `queued_too` every queued task is
    stopped with the reason `owner`. Returns True if anything changed."""
    if reason not in GOAL_STOP_REASONS:
        raise GoalError("that is not a reason to stop a goal")
    g = read_goal(root, goal)
    changed = False
    if not g["stopped"]:
        entries, plan, tidy = [], g["plan"], None
        if plan and plan["answer"] is None and not g["approved"]:
            plan = dict(plan, answer="no")
            entries.append(approval_answered_entry(when, goal, "", "no"))
            tidy = lambda ctx: _close_row(root, plan["row"], "No", when) if plan["row"] else None  # noqa: E731
        entries.append(goal_stopped_entry(when, goal, reason))
        _commit(root, when, now, _goal_events(root, goal), entries,
                lambda ctx: [(goal_dir(root, goal) / "goal.json", _dump(dict(g, plan=plan, stopped=reason), MAX_GOAL_FILE))],
                tidy=tidy)
        changed = True
    if queued_too:
        for task in list_tasks(root, goal):
            if read_task(root, goal, task)["state"] == "queued":
                change_state(root, goal, task, "stopped", "owner", when=when, now=now)
                changed = True
    return changed


# ------------------------------------------------------------------------------------------------ repair


def _file_state(root, goal, task):
    try:
        return read_task(root, goal, task)
    except GoalError:
        return None


def behind(root):
    """[(goal, task)] whose state file is behind the logbook (what a read-only command reports)."""
    out = []
    for goal, v in view(root).items():
        for task, tv in v.tasks.items():
            t = _file_state(root, goal, task)
            if t is not None and (t["state"] == "plan" or t["seq"] < tv.seq):
                out.append((goal, task))
    return out


def repair(root, *, when, now):
    """Make the files agree with the logbook, which wins (W9.R13.5). Idempotent. Returns a list of fixed words."""
    done = []
    for goal, v in view(root).items():
        if not goal_dir(root, goal).exists():
            continue
        g = read_goal(root, goal)
        want = dict(g)
        if v.approved:
            want.update(approved=True, builder=v.builder, tester=v.tester, goal_budget_uu=v.goal_budget)
        if v.stopped:
            want["stopped"] = v.stopped
        if v.planned and g["plan"] is None and v.plan_deadline:
            dl = _dt_epoch(v.plan_deadline)
            want["plan"] = {"asked": dl - g["plan_hours"] * 3600, "deadline": dl, "row": None, "answer": None}
        if want != g:
            _run_step("file", _write_file, goal_dir(root, goal) / "goal.json", _dump(want, MAX_GOAL_FILE))
            done.append(f"{goal} goal file")
        for task, tv in v.tasks.items():
            t = _file_state(root, goal, task)
            if t is None:
                continue
            if t["seq"] > tv.seq:
                _run_step("entry", _append_entry, root, repair_entry(when, goal, task, t["seq"], tv.seq))  # G-0711e: the logbook wins, and says so
                fixed = dict(t, state=tv.state, reason=tv.reason, seq=tv.seq)
                fixed.pop(BLOCKED_KEY, None)
                _run_step("file", _write_file, goal_dir(root, goal) / f"{task}.json", _dump(fixed, MAX_TASK_FILE))
                done.append(f"{goal} {task} file ahead")
                if gp.can_move(tv.state, "needs owner"):
                    change_state(root, goal, task, "needs owner", "unclear", when=when, now=now,
                                 facts=[("cause", {"word": "file_ahead_of_logbook"})])
                continue
            fixed = dict(t)
            a = t.get("approval")
            if t["state"] == "needs owner" and tv.state == "needs owner" and a and tv.deadline and t["seq"] == tv.seq \
                    and (_dt(a["deadline"]) != tv.deadline or bool(a.get("renewed")) != tv.renewed):
                # Q-1437: the renewal entry is written before the task file; a crash between them leaves the old deadline
                fixed["approval"] = dict(a, deadline=_dt_epoch(tv.deadline))
                fixed["approval"].pop("renewed", None)
                if tv.renewed:
                    fixed["approval"]["renewed"] = True
                _run_step("file", _write_file, goal_dir(root, goal) / f"{task}.json", _dump(fixed, MAX_TASK_FILE))
                done.append(f"{goal} {task} ask deadline")
                continue
            # Q-1989 (e2e63, e2e64): a file at the SAME position as the logbook but with another state (the logbook was cut back, the file was not).
            # Nothing writes a file at a position before its entry, so at an equal position the logbook wins, and says so once.
            differs = t["state"] != "plan" and t["seq"] == tv.seq > 0 and (t["state"], t["reason"]) != (tv.state, tv.reason)  # no entry yet (position 0) or `plan`: nothing to compare
            if differs:
                _run_step("entry", _append_entry, root, repair_entry(when, goal, task, t["seq"], tv.seq))
            if t["state"] == "plan" or t["seq"] < tv.seq or differs:
                fixed.update(state=tv.state, reason=tv.reason, seq=tv.seq)
                fixed.pop(BLOCKED_KEY, None)  # W56: the logbook's block, if its last state entry named one
                if tv.blocked is not None and tv.state == "needs owner":
                    fixed[BLOCKED_KEY] = dict(tv.blocked)
                for key in ("branch", "tip", "base", "commit"):
                    if getattr(tv, key):
                        fixed[key] = getattr(tv, key)
                if tv.state == "needs owner" and tv.deadline:
                    dl = _dt_epoch(tv.deadline)
                    title = _row_title(goal, task, tv.reason)
                    row = taskqueue.find_open(root, "decision", title)
                    fixed["approval"] = {"kind": "needs-owner", "asked": dl - wait_hours_for(root, g) * 3600, "deadline": dl,
                                         "row": row.id if row else None}
                _run_step("file", _write_file, goal_dir(root, goal) / f"{task}.json", _dump(fixed, MAX_TASK_FILE))
                done.append(f"{goal} {task} file differs" if differs else f"{goal} {task} file")
            if tv.seq:
                w = goallog.Writer(events_path(root, goal, task), lambda: now).open()
                data = goallog.read(events_path(root, goal, task).read_bytes() if events_path(root, goal, task).exists() else b"")[0]
                if sum(1 for e in data if e["kind"] == "state") < tv.seq:
                    _run_step("event", _append_event, w, "state",
                              {"from": tv.prev, "to": tv.state, "reason": tv.reason, "recovered": True})
                    done.append(f"{goal} {task} event")
    return done


def find_lost(root, holding=False):
    """[(goal, task)] that are `running` while no supervisor holds the lock (W9.R19.5). A command that holds the lock
    itself passes holding=True: any running task then belongs to a supervisor that is gone."""
    if not holding and not lock_free(root):
        return []
    out = []
    for goal in list_goals(root):
        for task in list_tasks(root, goal):
            t = _file_state(root, goal, task)
            if t is not None and t["state"] == "running" and task_free(root, goal, task):  # G-0256: its own supervisor is gone
                out.append((goal, task))
    return out


MAX_RESUMES = 3  # G-0256: how often one task goes back to `queued` after its supervisor ended


def _last_start(root, goal, task):
    """(the last move into `running` was a fix try, how often the task was resumed so far, the state and the reason the
    task had before that move), read from the logbook."""
    fix, resumes, origin, state = False, 0, (None, None), (None, None)
    for e in logbook.read_checked(root):
        if getattr(e, "source", None) != SOURCE:
            continue
        r = parse_entry(e)
        if r.kind != "state" or (r.goal, r.task) != (goal, task):
            continue
        if r.new == "running":
            fix, origin = r.fix_try, state
        elif (r.new, r.reason) == ("queued", "resumed"):
            resumes += 1
        state = (r.new, r.reason)
    return fix, resumes, origin


LOST_FACT = [("cause", {"word": "supervisor_lost"})]


def mark_lost(root, *, when, now, holding=False):
    """Every running task with no supervisor ends its run here. G-0256: a task run (not a fix try) goes back to `queued`
    with the reason `resumed`, at most MAX_RESUMES times, and its next start goes on from the work that is kept
    (`goalrun.lost_point`). A fix try that was lost goes back to where the task was before the try, `in review` at its
    reviewed tip or `failed` with its reason, and no try is counted: the next look of the loop may try again. A task
    past the count, or one whose history cannot be read, is `stopped (supervisor)` as before. Q-1988: a task whose file
    and logbook name different states is left as it is (nothing is written for it, `LOST_MISMATCH` names it). Returns
    every task that was moved."""
    lost = find_lost(root, holding)
    LOST_MISMATCH.clear()
    return [(goal, task) for goal, task in lost if _lose_one(root, goal, task, when, now)]


LOST_MISMATCH = []  # Q-1988: the (goal, task, words) of each lost task that was left alone because its file and logbook disagree


def resumes_of(root, goal, task):
    """G-0716n (guide note 6): (how often the task was resumed so far, whether its last start was a fix try), read from the logbook. A history
    that cannot be read answers (MAX_RESUMES, True): no further resume. Never raises."""
    try:
        fix, resumes, _origin = _last_start(root, goal, task)
        return resumes, fix
    except Exception:  # noqa: BLE001
        return MAX_RESUMES, True


def mark_lost_one(root, goal, task, *, when, now):
    """G-0715i (E41-30): the same end as `mark_lost`, for ONE task whose run just ended in a way nobody logged (still `running`, its own
    task lock free). True when the task was moved. Other lanes' running tasks are not looked at, and the goal lock need not be free."""
    t = _file_state(root, goal, task)
    if t is None or t["state"] != "running" or not task_free(root, goal, task):
        return False
    return _lose_one(root, goal, task, when, now)


def _lose_one(root, goal, task, when, now):
    """True when the task was moved, False when its file and logbook disagree (Q-1988: nothing is written)."""
    try:
        try:
            fix, resumes, origin = _last_start(root, goal, task)
        except UmwayiError:
            fix, resumes, origin = True, MAX_RESUMES, (None, None)
        try:
            if not fix and resumes < MAX_RESUMES:
                change_state(root, goal, task, "queued", "resumed", when=when, now=now)
                return True
            t = read_task(root, goal, task)
            if fix and origin[0] == "in review" and t.get("branch") and t.get("tip"):
                change_state(root, goal, task, "in review", "checked", when=when, now=now, branch=t["branch"], tip=t["tip"],
                             not_done="nodiff", facts=LOST_FACT)
                return True
            if fix and origin[0] == "failed" and origin[1] in gp.REASONS["failed"]:
                change_state(root, goal, task, "failed", origin[1], when=when, now=now, facts=LOST_FACT)
                return True
        except LogMismatch:
            raise
        except GoalError:
            pass  # that move was refused: the old end below
        change_state(root, goal, task, "stopped", "supervisor", when=when, now=now)
        return True
    except LogMismatch as e:
        LOST_MISMATCH.append((goal, task, str(e)))
        return False


def stopped_of(root, tasks):
    """Those of `tasks` ((goal, task) pairs) whose file says `stopped` now."""
    out = []
    for goal, task in tasks or ():
        t = _file_state(root, goal, task)
        if t is not None and t["state"] == "stopped":
            out.append((goal, task))
    return out
