"""G-0682d: nothing watched `main` after a merge, so a red main that passed the checks and the vote of its pull request
stayed red until a person wrote the row. This module reads the CI of the newest commits of `main`, finds the culprit and
queues ONE gap row so that goal creation plans the revert or the fix.

Copied from the Chromium sheriff (keep main green, find the culprit change, revert it first, reland with the fix),
from Zuul's gate (a red main after the gate is a gate fault, so it is filed as one) and from Facebook's and Google's
autorevert (find the first red commit of a red main by walking the merge list back to the last green one).

What it does, once per slice:
  1. it reads the newest commits of `main` and the newest workflow runs of each, through the same gh seam as
     `umwayi/goalci.py` (an injected `ask` and `runs`; this module starts no process and imports no network library);
  2. the first commit with a decided answer says whether main is green or red. Runs still going, cancelled runs and a
     commit with no runs are undecided and are passed over;
  3. when main is red, it walks back over the red commits to the last green one. The oldest red commit of that run whose own
     checks failed a workflow that failed on the head is the culprit (the flake guard; the read gives workflow names, not test
     names). Its pull request number comes from the merge message;
  4. a red head must be seen at two reads in a row before anything is queued (a flake or a run that is only late);
  5. it queues one task row for the culprit (never twice for one commit) and says one fixed line.

It never reverts, merges, pushes or opens a pull request. A revert is a git command, so a revert pull request stays a goal
that the loop builds from the row. It never raises: a read that fails says nothing and the next slice asks again.
"""

from __future__ import annotations

import json
import re

from umwayi import fsutil, gapfeed, goalci, taskqueue

FILE = ".umwayi/main-watch.json"
MAX_FILE = 16 * 1024
MAX_LOOK = 12  # commits of main read in one pass
KEEP_FED = 20  # culprit commits remembered as already queued
LINE_RED = "Main watch: main is red at %s (check %s). The culprit is %s. Gap queued: %s."
LINE_WAIT = "Main watch: main is red at %s (check %s). It is queued only if it is still red at the next read."
LINE_ALREADY = "Main watch: main is red at %s (check %s). The culprit %s is already queued."
LINE_GREEN = "Main watch: main is green again at %s."
LINE_NO_ROW = "Main watch: main is red at %s (check %s). The culprit is %s. The gap row could not be written."
_SHA = re.compile(r"[0-9a-f]{40}")
_PR = re.compile(r"(?:Merge pull request #|\(#)([0-9]{1,9})\b")
_GOAL = re.compile(r"\bG-[A-Z]?[0-9]{4,}\b")
_NAME = re.compile(r"[^A-Za-z0-9 ._-]+")
GREEN, RED, UNDECIDED = "green", "red", "undecided"


def commits_argv(gh, repo, branch="main"):
    """`gh api repos/REPO/commits?sha=main&per_page=N`. Pure. Raises ValueError for a gh path or repo outside its shape."""
    if branch != "main":
        raise ValueError("bad branch")
    if not (isinstance(gh, str) and gh.startswith("/") and isinstance(repo, str) and goalci._REPO.fullmatch(repo)):
        raise ValueError("bad gh or repo")
    return [gh, "api", f"repos/{repo}/commits?sha={branch}&per_page={MAX_LOOK}"]


def read_commits(gh, repo, ask=None):
    """[(sha, first line of the message)], newest first, or None when the answer cannot be read."""
    try:
        out = (ask or goalci._ask)(commits_argv(gh, repo))
        d = None if out is None else json.loads(out.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    if not isinstance(d, list):
        return None
    rows = []
    for r in d:
        sha = r.get("sha") if isinstance(r, dict) else None
        msg = (r.get("commit") or {}).get("message") if isinstance(r, dict) and isinstance(r.get("commit"), dict) else None
        if not (isinstance(sha, str) and _SHA.fullmatch(sha) and isinstance(msg, str)):
            return None
        rows.append((sha, msg))
    return rows


def judge(runs):
    """(GREEN | RED | UNDECIDED, sorted names of the failed workflows) for the runs of one commit. Pure."""
    if not runs:
        return UNDECIDED, ()
    bad = sorted({_NAME.sub("", str(r.get("workflowName", "")))[:40].strip() or "ci" for r in runs
                  if r.get("conclusion") in goalci._FAILED})
    if bad:
        return RED, tuple(bad)
    if all(r.get("status") == "completed" and r.get("conclusion") == "success" for r in runs):
        return GREEN, ()
    return UNDECIDED, ()


def find_culprit(commits, state_of):
    """(verdict, head, culprit, check): `verdict` is GREEN, RED or UNDECIDED for the newest decided commit; `head` is that
    commit; for RED `culprit` is the oldest commit of the red run that reaches back to the last green one and `check` names the
    failed workflow of the head. Flake guard: the culprit's OWN runs must have failed a workflow that failed on the head, so a red
    commit that failed another check (an older, different failure) ends the walk and is never named. `state_of(sha)` gives
    (verdict, names). Pure."""
    head = None
    culprit = None
    names = ()
    for sha, _msg in commits:
        verdict, got = state_of(sha)
        if verdict == UNDECIDED:
            continue
        if head is None:
            if verdict == GREEN:
                return GREEN, sha, None, ""
            head, names = sha, got
        if verdict == GREEN or not set(got) & set(names):
            break
        culprit = sha
    if head is None:
        return UNDECIDED, None, None, ""
    return RED, head, culprit, names[0]


def pr_number(message):
    m = _PR.search(message or "")
    return int(m.group(1)) if m else None


def title(sha, message, check):
    """The row title. Names the pull request, its goal when the message has one, the failed check and the ask. Pure."""
    n = pr_number(message)
    g = _GOAL.search(message or "")
    who = ("PR %d" % n if n else "commit %s" % sha[:7]) + (" of goal %s" % g.group(0) if g else "")
    return "Main is red after %s (check %s): plan a revert of that change, or a fix, then re-land it" % (who, check)


def _read(root):
    try:
        d = json.loads(fsutil.read_regular(root / FILE, MAX_FILE).decode("utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, UnicodeDecodeError, RecursionError, AttributeError):
        return {}


def _save(root, d):
    try:
        (root / FILE).parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(root / FILE, json.dumps(d, sort_keys=True).encode("utf-8"), 0o600)
    except OSError:
        pass


def watch(root, repo, gh, when, say=gapfeed.say, ask=None, runs=None):
    """One read of main. Returns one of `green`, `red_wait`, `queued`, `already`, `no_row`, `unread`, `undecided`. Never raises."""
    try:
        from pathlib import Path
        root = Path(str(root))
        commits = read_commits(gh, repo, ask)
        if not commits:
            return "unread"
        get = runs or goalci.read_runs
        seen = {}

        def state_of(sha):
            if sha not in seen:
                seen[sha] = judge(get(gh, repo, sha))
            return seen[sha]

        verdict, head, culprit, check = find_culprit(commits, state_of)
        st = _read(root)
        if verdict == UNDECIDED:
            return "undecided"
        if verdict == GREEN:
            if st.get("red"):
                say(LINE_GREEN % head[:7])
            _save(root, {"fed": st.get("fed", [])[-KEEP_FED:], "red": ""})
            return "green"
        fed = [x for x in st.get("fed", []) if isinstance(x, str)][-KEEP_FED:]
        if culprit in fed:
            if st.get("red") != head:
                say(LINE_ALREADY % (head[:7], check, culprit[:7]))
            _save(root, {"fed": fed, "red": head})
            return "already"
        if st.get("red") != head:
            say(LINE_WAIT % (head[:7], check))
            _save(root, {"fed": fed, "red": head})
            return "red_wait"
        msg = dict(commits)[culprit]
        text = title(culprit, msg, check)
        if len(text) > taskqueue.MAX_TITLE or "|" in text:
            return "no_row"
        if gapfeed.closed_gap(root, text):
            _save(root, {"fed": fed + [culprit], "red": head})
            return "already"
        row, added = taskqueue.add_row(root, "task", text, "Plan this gap as a task. Answering this queue item starts nothing.", when, True)
        _save(root, {"fed": fed + [culprit], "red": head})
        say(LINE_RED % (head[:7], check, culprit[:7], row.id))
        return "queued" if added else "already"
    except Exception:  # noqa: BLE001  a watch never stops a slice
        try:
            say(LINE_NO_ROW % ("unknown", "unknown", "unknown"))
        except Exception:  # noqa: BLE001
            pass
        return "no_row"
