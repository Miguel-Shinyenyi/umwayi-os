"""G-0692a (e2e35 log lines 1062-1125): a builder refused a tool (or ended nonzero) left an edit in the task tree, and the next fix
try found it dirty, said `NOT counted (worktree_not_clean)` and started again every 20 s without end. Real git, real worktrees.

Fixes under test: the task's own leftover edits are saved as a patch and the try runs and counts (reason `builder`, and any failed
reason in shadow mode); restarts that cannot be saved are bounded (`goalrun.NOT_CLEAN_FREE` in a row, then the try counts); the Audit
line of two lanes is said once (`saidmemo`)."""
from __future__ import annotations

import subprocess
import os
import types
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, T1, fix_builder
from umwayi import auditor, gapfeed, goalgit as gg, goallog, goalloop, goalrun as gr, goalstate as gs, saidmemo


class DirtyRestart(FixCase):
    def wt(self, goal):
        return gg.worktree_path(gg.real_root(self.root), goal, T1)

    def builder_failed_task(self):
        """A builder that edits a tracked file, does not commit and exits 1: the task is failed (builder), the edit stays in the tree."""
        goal = self.approved(n=1)
        steps = [{"write": "umwayi/piece1.py", "text": "x = 99\n"}, {"exit": 1}]
        out = self.run_task(goal, T1, [{"steps": steps, "spend": 1}])
        self.assertEqual((out.state, out.reason), ("failed", "builder"), self.out)
        self.assertIn("x = 99", (Path(self.wt(goal)) / "umwayi" / "piece1.py").read_text())
        return goal

    def tries(self, goal):
        evs = goallog.read(gs.events_path(self.root, goal, T1).read_bytes())[0]
        return [e for e in evs if e["kind"] in ("fix_try", goallog.NOT_CLEAN_FREE_KIND)]

    def test_a_builders_leftover_edit_is_saved_and_the_next_try_runs_and_counts(self):
        goal = self.builder_failed_task()
        self.out.clear()
        o = self.passing_try(goal, 1)
        self.assertEqual((o.exit, o.state), (0, "in review"), self.out)
        # G-0708: since G-0706e (the WIP commit) the builder's in-scope leftover is committed on the task branch when the try fails, so the tree
        # is clean at the next try and nothing is moved to a `.outside` folder (that folder is for files the WIP commit may not take: see the stray tests)
        self.assertFalse((gs.goal_dir(self.root, goal) / "T-01.outside" / "umwayi" / "piece1.py").exists())
        wip = subprocess.run(["git", "-C", str(self.root), "log", "--format=%s", "--all", "--", "umwayi/piece1.py"], capture_output=True, text=True).stdout
        self.assertIn("WIP", wip)
        self.assertEqual([(e["kind"], e["data"].get("result")) for e in self.tries(goal)], [("fix_try", "passed")])

    def test_a_failed_tests_tree_that_is_not_ours_still_refuses_not_counted(self):
        goal = self.failed_task()  # failed (tests): a stray file is no failed builder's leftover
        (Path(self.wt(goal)) / "stray.txt").write_text("s\n")
        o = self.passing_try(goal, 1)
        self.assertEqual((o.exit, o.state, o.word), (3, "failed", "worktree_not_clean"))
        self.assertEqual([e["kind"] for e in self.tries(goal)], [goallog.NOT_CLEAN_FREE_KIND])
        self.assertTrue((Path(self.wt(goal)) / "stray.txt").exists())

    def test_in_shadow_mode_any_failed_reason_saves_and_runs(self):
        goal = self.failed_task()  # failed (tests)
        (Path(self.wt(goal)) / "stray.txt").write_text("s\n")
        with mock.patch.object(gapfeed, "shadow_on_root", return_value=True):
            o = self.passing_try(goal, 1)
        self.assertEqual((o.exit, o.state), (0, "in review"), self.out)
        self.assertEqual((gs.goal_dir(self.root, goal) / "T-01.outside" / "stray.txt").read_text(), "s\n")

    def test_restarts_that_cannot_be_saved_are_bounded_then_the_try_counts(self):
        goal = self.failed_task()
        (Path(self.wt(goal)) / "stray.txt").write_text("s\n")
        words = []
        for _ in range(gr.NOT_CLEAN_FREE):
            words.append(self.passing_try(goal, 1).word)
        self.assertEqual(words, ["worktree_not_clean"] * gr.NOT_CLEAN_FREE)
        self.assertEqual([e["kind"] for e in self.tries(goal)], [goallog.NOT_CLEAN_FREE_KIND] * gr.NOT_CLEAN_FREE)
        self.out.clear()
        o = self.passing_try(goal, 1)
        self.assertEqual(o.state, "failed", self.out)
        last = self.tries(goal)[-1]
        self.assertEqual((last["kind"], last["data"]["result"], last["data"]["cause"]), ("fix_try", "failed", "tree_not_clean"))
        self.assertTrue((Path(self.wt(goal)) / "stray.txt").exists(), "nothing is deleted")

    def test_a_counted_try_ends_the_streak_and_the_cap_ends_the_loop(self):
        goal = self.failed_task()
        (Path(self.wt(goal)) / "stray.txt").write_text("s\n")
        for _ in range(gr.NOT_CLEAN_FREE * 4):
            o = self.passing_try(goal, 1)
            if self.task_state(goal) == ("needs owner", "fix_cap"):
                break
        else:
            self.fail(f"the loop never ended {o} {self.task_state(goal)} {len(self.tries(goal))}")
        failed = [e for e in self.tries(goal) if e["kind"] == "fix_try"]
        self.assertEqual(len(failed), 3)  # three counted tries, each after three free restarts


class AuditOnce(unittest.TestCase):
    def test_two_lanes_say_the_audit_line_once(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".umwayi" / "goals").mkdir(parents=True)
            said = []

            def lane():
                ctx = types.SimpleNamespace(root=root, when="2026-12-26", say=lambda *a: said.append(a[0]), now=1000)
                with mock.patch.object(goalloop, "_runnable_goal_count", lambda c: 1), \
                        mock.patch.dict(os.environ, {saidmemo.ENV_RUN: "slice-1"}), \
                        mock.patch.object(auditor, "audit", lambda r, w, say=None, **k: say("Audit: done 7, partial 3.")):
                    goalloop._audit(ctx, types.SimpleNamespace(said=set()))  # a fresh lane state each time
            lane()
            lane()
            self.assertEqual(said, ["Audit: done 7, partial 3."])


if __name__ == "__main__":
    unittest.main()
