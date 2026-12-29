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

    def test_a_missing_own_part_keeps_the_old_end(self):
        self.run.own = ("docs-parts/status-log/x.md",)
        self.assertFalse(self.go())


if __name__ == "__main__":
    unittest.main()
