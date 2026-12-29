"""Q-1798 (Sweep-02): one GitHub read for all open pull requests of a poll, not one `gh pr view` for each.

The driver polled the checks of every pull request it waits for with its own `gh` call every CI_POLL_S (30 s). With N open pull requests that
is N calls a poll. `PrBatch` asks `gh pr list --state open --json ...` once and answers every number from that one list for `ttl` seconds
(a poll is far apart from the next one, so each poll costs one call). It is the way a merge queue or a status dashboard reads GitHub: one list
call, a short cache, an explicit `drop()` after a step that changes a pull request (a merge, a judge turn).

The answers match `shadow.ci_running` and `shadow.own_pr_facts` (a test pins that on the same JSON). A number that is not in the open list
(merged, closed, or the list is cut) is asked with the old single call, once for the same ttl. A reader that a test replaced on `shadow` is
honoured: the batch is used only while `shadow.ci_running` and `shadow.own_pr_facts` are the originals. Standard library and `shadow` only."""
from __future__ import annotations

import json
import subprocess
import time

from deploy import shadow

TTL_S = 5.0  # one list read answers every pull request for this long
LIMIT = 100  # open pull requests of one list read
FIELDS = "number,state,isDraft,mergeStateStatus,statusCheckRollup"
_ORIG_CI_RUNNING = shadow.ci_running
_ORIG_OWN_PR_FACTS = shadow.own_pr_facts


def _run(argv, cwd):
    """(return code, stdout) of one command; (1, "") when it cannot run."""
    try:
        p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=120, check=False)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return p.returncode, p.stdout or ""


def ci_running_from(d) -> bool | None:
    """The answer of `shadow.ci_running` from one pull request dict (`isDraft`, `statusCheckRollup`). Pure."""
    try:
        checks = d.get("statusCheckRollup") or []
        draft = d.get("isDraft") is True
    except AttributeError:
        return None
    state = d.get("state")
    if isinstance(state, str) and state != "OPEN":
        return False  # H-06: a closed or merged pull request runs no checks (as `shadow.ci_running`)
    return draft or shadow.checks_running(checks) or shadow.checks_not_started(checks)


def own_pr_facts_from(d) -> dict | None:
    """The answer of `shadow.own_pr_facts` from one pull request dict. Pure."""
    try:
        checks = [c for c in (d.get("statusCheckRollup") or []) if isinstance(c, dict)]
    except (AttributeError, TypeError):
        return None
    pending = sum(1 for c in checks if c.get("status") in shadow._RUNNING or c.get("state") in shadow._RUNNING or ("status" in c and not c.get("conclusion")))
    failed = sum(1 for c in checks if c.get("conclusion") in shadow._FAILED_CONCLUSIONS or c.get("state") in shadow._FAILED_STATES)
    if not pending and shadow.checks_not_started(checks):
        pending = len([c for c in checks if c.get("workflowName")])
    return {"state": d.get("state"), "draft": d.get("isDraft") is True, "pending": pending, "failed": failed,
            "green": shadow.checks_green(checks) and d.get("isDraft") is not True, "merge_state": d.get("mergeStateStatus")}


class PrBatch:
    """The open pull requests of one root, read with one `gh` call and kept for `ttl` seconds. `clock` and `run` are the seams of a test."""

    def __init__(self, clock=time.monotonic, run=_run, ttl=TTL_S):
        self.clock, self.run, self.ttl = clock, run, ttl
        self.calls = 0  # list reads made, for the log and the tests
        self._root, self._at, self._rows = None, None, {}
        self._single = {}  # number -> (time, dict or None): a number that the list does not hold

    def drop(self) -> None:
        """Forget what was read: the next question reads again. Called after a step that changes a pull request."""
        self._at, self._rows, self._single = None, {}, {}

    def _load(self, root) -> bool:
        now = self.clock()
        if self._root == root and self._at is not None and now - self._at < self.ttl:
            return True
        self.calls += 1
        code, text = self.run(["gh", "pr", "list", "--state", "open", "--limit", str(LIMIT), "--json", FIELDS], root)
        try:
            rows = json.loads(text) if code == 0 else None
        except ValueError:
            rows = None
        self._root = root
        if not isinstance(rows, list):
            self._at, self._rows = None, {}  # GitHub could not be asked: the next question tries again
            return False
        self._at, self._rows, self._single = now, {r["number"]: r for r in rows if isinstance(r, dict) and isinstance(r.get("number"), int)}, {}
        return True

    def view(self, root, number):
        """The dict of one pull request, from the list or (for a number not in it) one single read; None when GitHub could not be asked."""
        root = str(root)
        if not self._load(root):
            return None
        if number in self._rows:
            return self._rows[number]
        got = self._single.get(number)
        if got is not None and self.clock() - got[0] < self.ttl:
            return got[1]
        code, text = self.run(["gh", "pr", "view", str(number), "--json", FIELDS], root)
        try:
            d = json.loads(text) if code == 0 else None
        except ValueError:
            d = None
        d = d if isinstance(d, dict) else None
        self._single[number] = (self.clock(), d)
        return d

    def state(self, root, number) -> str | None:
        """H-06: OPEN, CLOSED or MERGED for one pull request, from the same list read; None when GitHub could not be asked or a reader was replaced."""
        if shadow.ci_running is not _ORIG_CI_RUNNING:
            return None  # a replaced reader (a test, a fake) means no real GitHub: nothing is known, so nothing is dropped
        d = self.view(root, number)
        got = d.get("state") if isinstance(d, dict) else None
        return got if got in ("OPEN", "CLOSED", "MERGED") else None

    def ci_running(self, root, number) -> bool | None:
        if shadow.ci_running is not _ORIG_CI_RUNNING:
            return shadow.ci_running(root, number)  # a replaced reader (a test, a fake) is asked as it was
        d = self.view(root, number)
        return None if d is None else ci_running_from(d)

    def is_draft(self, root, number) -> bool | None:
        """N29 (E56-12): True when the pull request is an open draft, so its checks are skipped, not running. None when GitHub could not be
        asked or a reader was replaced (a test, a fake): then the old words are kept."""
        if shadow.ci_running is not _ORIG_CI_RUNNING:
            return None
        d = self.view(root, number)
        return None if not isinstance(d, dict) else d.get("isDraft") is True and d.get("state", "OPEN") == "OPEN"

    def own_pr_facts(self, root, number) -> dict | None:
        if shadow.own_pr_facts is not _ORIG_OWN_PR_FACTS:
            return shadow.own_pr_facts(root, number)
        d = self.view(root, number)
        return None if d is None else own_pr_facts_from(d)
