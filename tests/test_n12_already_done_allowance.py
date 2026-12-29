"""N12 (Q-1818, Q-1858, Q-1900, Q-1901). Fixtures of the two faults seen in e2e50 and e2e53.

Q-1901 (e2e53 G-M0191 T-01): a yes that said `not added yet (leftover)` promised "the next yes", which nobody gives to a queued task, so the allowance was
never added. The start now adds it once, when only what the start clears itself is left over. Real `_grant_allowance` and `settle_pending_allowance`.

Q-1858 (e2e50 G-M0175, e2e53 G-M0191): an `already_done` fix try counted as a failed try. The fix try closes it free when the files are on main, and sends
the kept branch to review (a pull request) when they are not and the branch holds the work. Real `_Run.publish_kept_satisfied` on a planted repo."""
from __future__ import annotations

import dataclasses
import os
import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import cmdsupport as cs
from umwayi import goal as gl, goalrun as gr, goalstate as gs


class Q1901(cs.CmdCase):
    def setUp(self):
        super().setUp()
        self.goal = self.g_approved()
        t = gs.read_task(self.root, self.goal, "T-01")
        gs.write_task(self.root, self.goal, "T-01", dict(t, spent_uu=500))
        gs.change_state(self.root, self.goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock())
        from tests.test_muse_try_06 import _open_units
        (self.root / "units.yaml").write_text(_open_units("open"), encoding="utf-8")

    def panel_yes(self):
        return gl._grant_allowance(dataclasses.replace(self.ctx(), panel="panel_answer"), self.goal, "T-01", "fix_cap")

    def own_branch_left(self):
        return mock.patch.object(gl.gg, "leftover", lambda root, goal, task=None: [("task-branch", "umwayi/g-0001-t-01")])

    def test_a_yes_on_an_own_leftover_is_added_at_the_next_start_once(self):
        with self.own_branch_left():
            first = self.panel_yes()
            self.assertIn("not added yet", first[0])
            self.assertIn("at the next start", first[0])
            self.assertTrue(gl._pending_path(self.ctx(), self.goal, "T-01").exists())
            gs.change_state(self.root, self.goal, "T-01", "queued", "answered", when=self.when, now=self.clock())
            said = []
            c = self.ctx()
            c.say = lambda *a: said.extend(a)
            self.assertTrue(gl.settle_pending_allowance(c, self.goal, "T-01"), said)
            self.assertTrue(any("UU added" in s and "is added now" in s for s in said), said)
            before = gs.read_task(self.root, self.goal, "T-01")["packet"]["budget_uu"]
            self.assertFalse(gl.settle_pending_allowance(c, self.goal, "T-01"), "a second start adds nothing")
            self.assertEqual(gs.read_task(self.root, self.goal, "T-01")["packet"]["budget_uu"], before)
            self.assertFalse(gl._pending_path(self.ctx(), self.goal, "T-01").exists())

    def repeat_start(self, renew):
        """N-17 (G-0421 note 4): a container cut after the grant but before the mark was removed starts again with the mark on the Volume."""
        with self.own_branch_left():
            self.assertIn("not added yet", self.panel_yes()[0])  # the real yes writes the mark
            gs.change_state(self.root, self.goal, "T-01", "queued", "answered", when=self.when, now=self.clock())
            self.assertTrue(gl.settle_pending_allowance(self.ctx(), self.goal, "T-01"))
            once = gs.read_task(self.root, self.goal, "T-01")
            grants = list(gs.read_goal(self.root, self.goal).get(gs.ALLOWANCES_KEY, []))
            self.assertEqual(len(grants), 1)
            gl._pending_note(self.ctx(), self.goal, "T-01", True, renew)  # the cut: the mark is back
            self.assertFalse(gl.settle_pending_allowance(self.ctx(), self.goal, "T-01"), "the repeated start adds nothing")
            self.assertEqual(gs.read_task(self.root, self.goal, "T-01")["packet"]["budget_uu"], once["packet"]["budget_uu"])
            self.assertEqual(gs.read_goal(self.root, self.goal).get(gs.ALLOWANCES_KEY, []), grants)
            self.assertFalse(gl._pending_path(self.ctx(), self.goal, "T-01").exists(), "the stale mark is removed")

    def test_a_start_that_repeats_after_a_cut_adds_the_allowance_once(self):
        self.repeat_start(False)

    def test_a_renewal_start_that_repeats_after_a_cut_adds_the_allowance_once(self):
        self.repeat_start(True)

    def test_another_kind_of_leftover_keeps_the_allowance_waiting(self):
        other = mock.patch.object(gl.gg, "leftover", lambda root, goal, task=None: [("unlisted", "/x/y")])
        with other:
            self.assertIn("not added yet", self.panel_yes()[0])
            gs.change_state(self.root, self.goal, "T-01", "queued", "answered", when=self.when, now=self.clock())
            self.assertFalse(gl.settle_pending_allowance(self.ctx(), self.goal, "T-01"))
            self.assertTrue(gl._pending_path(self.ctx(), self.goal, "T-01").exists())

    def test_a_task_with_no_mark_is_left_alone(self):
        self.assertFalse(gl.settle_pending_allowance(self.ctx(), self.goal, "T-01"))


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}).stdout


class PlainGit:
    def head(self, root, path):
        return git(path, "rev-parse", "HEAD").strip()

    def count_ahead(self, root, path, base):
        return int(git(path, "rev-list", "--count", f"{base}..HEAD"))

    def status(self, root, path):
        return [line for line in git(path, "status", "--porcelain").splitlines() if line]

    def changed(self, root, path, base):
        return [tuple(line.split("\t", 1)) for line in git(path, "diff", "--name-status", base, "HEAD").splitlines()]


class Q1858(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.wt = Path(os.path.realpath(tmp.name)) / "wt"
        self.wt.mkdir()
        git(self.wt, "init", "-q", "-b", "main")
        (self.wt / "a.py").write_text("one\n")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-q", "-m", "base")
        self.base = git(self.wt, "rev-parse", "HEAD").strip()
        (self.wt / "b.py").write_text("work\n")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-q", "-m", "an earlier try's work")  # on the branch only
        self.said = []
        run = types.SimpleNamespace(goal="G-1", task="T-01", fix_started=True, own=(), t={"base": self.base}, said=self.said)
        run.say = self.said.append
        run.claim_untrusted = lambda: False
        run.satisfied_on_main = lambda: False
        self.run = run

    def go(self):
        with mock.patch.object(gr, "GIT", PlainGit()):
            return gr._Run.publish_kept_satisfied(self.run, gr.GIT, self.wt, "/r")

    def test_the_kept_branch_goes_on_to_review_and_the_diff_is_set(self):
        self.assertTrue(self.go())
        self.assertEqual(self.run.own_diff, (self.base, self.run.tip, ("b.py",)))
        self.assertEqual(self.run.nfiles, 1)
        self.assertTrue(any("goes to review" in s for s in self.said), self.said)

    def test_files_on_main_are_not_published_the_loop_closes_them(self):
        self.run.satisfied_on_main = lambda: True
        self.assertFalse(self.go())

    def test_an_untrusted_claim_a_first_build_and_a_branch_with_no_work_keep_the_old_end(self):
        self.run.claim_untrusted = lambda: True
        self.assertFalse(self.go())
        self.run.claim_untrusted = lambda: False
        self.run.fix_started = False
        self.assertFalse(self.go())
        self.run.fix_started = True
        git(self.wt, "reset", "-q", "--hard", self.base)
        self.assertFalse(self.go())

    def counted(self, swap, cause, reason, bounds_used):
        """The real `_FixRun.move` for a fix try that ends `failed` with `cause`; True when it was counted (one `fix_try` event)."""
        run = gr._FixRun.__new__(gr._FixRun)
        run.__dict__.update(fix_started=True, try_done=False, origin=("failed", "empty"), blocked_failed=False, no_change_swap=False,
                            satisfied_swap=swap, repair=False, capped=False, goal="G-0001", task="T-01", try_n=1)
        events = [{"kind": "state", "data": {"from": "running", "to": "failed", "reason": "empty", "recovered": False}}] * bounds_used
        run.read_fix_events = lambda: events
        run.record_event, run.note_failed_try, run.say = mock.Mock(), mock.Mock(), mock.Mock()
        run.stamp_builder = lambda d: d
        run.queue_gap = run.close_failed_row = lambda *a: None
        run.satisfied_on_main = lambda: False  # the files are NOT on main
        with mock.patch.object(gr._Run, "move", return_value="moved"):
            gr._FixRun.move(run, "failed", reason, facts=[("cause", {"word": cause})])
        return run.record_event.call_count == 1

    def test_work_off_main_with_an_already_done_answer_still_counts_when_it_is_a_real_failure(self):
        """N-17 (G-0421 note 3). `_FixRun.move` is the one place a try is counted. The branch holds work that main does not hold."""
        self.assertTrue(self.counted(True, "already_done", "empty", gr.SATISFIED_FREE), "the free bound is spent: the try counts")
        self.assertTrue(self.counted(False, "already_done_untrusted", "outcome", 0), "an untrusted claim (a check failed last) counts")
        self.assertTrue(self.counted(True, "tests", "tests", 0), "the swap flag left by the publish path frees only the cause already_done")
        self.assertFalse(self.counted(True, "already_done", "empty", 0), "control: the free try the new path relies on is still free")

    def test_a_claim_after_a_failed_check_is_not_published_though_the_branch_holds_work(self):
        self.run.claim_untrusted = lambda: True
        self.assertFalse(self.go())
        self.assertEqual(len(self.said), 1)  # N-31 (Q-1914): the one line names the cause
        self.assertIn("(cause: claim_untrusted;", self.said[0])

    def test_a_missing_own_part_keeps_the_old_end(self):
        self.run.own = ("docs-parts/status-log/x.md",)
        self.assertFalse(self.go())


if __name__ == "__main__":
    unittest.main()
