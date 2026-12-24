"""G-0037 T-01: stacked tasks. A queued task may start when every earlier task of its goal is merged or in review, and its
base is then the branch tip of the latest earlier task in review instead of `main`.

The supervisor runs for real (`goalrun.supervise`, the core of `goal run`), with fake agents as real child processes and
the system `git` in a temporary repo, as in tests/goal/test_goalrun.py.
"""

import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_goalrun import StartCase
from umwayi import goalgit as gg
from umwayi import goalrun as gr
from umwayi import goalstate as gs


def scripts(goal, task, n):
    """A clean builder for task `task` (it writes umwayi/pieceN.py, a file of its own packet), a tester that passes and a
    guide's check that accepts."""
    return [{"steps": rs.builder_steps(goal=goal, task=task, n=n), "spend": 5}, {"steps": rs.tester_steps(), "spend": 2},
            {"steps": rs.check_steps(), "spend": 2}]


class StackCase(StartCase):
    SHARED = "umwayi/shared.py"  # G-0563: the plans overlap, so a task stacks on the earlier one in review (None: disjoint)

    def planned(self, n=2, **kw):
        from tests.goal.goalsupport import plan_bytes
        from umwayi import goalpacket as gp
        goal = self.started(**kw)
        gs.record_plan(self.root, goal, gp.parse_plan(plan_bytes(n, shared=self.SHARED)), "claude-guide", when=self.when,
                       now=self.clock())
        return goal

    def branch_tip(self, task):
        return rs.git(self.root, "rev-parse", gg.task_branch(self.goal, task))

    def supervise(self, script_list=()):
        self.make_env(script_list)
        return gr.supervise(self.env, self.goal)

    def t01_in_review(self, n=2):
        self.goal = self.approved(n)
        out = self.supervise(scripts(self.goal, "T-01", 1))
        self.assertEqual((out.exit, out.state), (0, "in review"), out)
        self.assertEqual(self.state(self.goal, "T-01"), "in review")

    def start_entry(self, task):
        return [e.added for e in self.entries() if f"task {task}" in e.added and "queued to running" in e.added]


class InReviewTests(StackCase):
    def test_with_t01_in_review_goal_run_starts_t02_on_the_branch_tip_of_t01(self):
        self.t01_in_review()
        tip1 = self.branch_tip("T-01")
        main = rs.git(self.root, "rev-parse", "main")
        self.assertNotEqual(tip1, main)
        out = self.supervise(scripts(self.goal, "T-02", 2))
        self.assertEqual((out.exit, out.state, out.reason), (0, "in review", "checked"), out)
        t2 = gs.read_task(self.root, self.goal, "T-02")
        self.assertEqual(t2["base"], tip1)  # the base is the branch tip of T-01, not main
        self.assertEqual(rs.git(self.root, "rev-parse", gg.task_branch(self.goal, "T-02") + "~1"), tip1)
        [entry] = self.start_entry("T-02")
        self.assertIn(tip1, entry)
        self.assertEqual(self.state(self.goal, "T-01"), "in review")  # T-01 is untouched
        self.assertEqual(rs.git(self.root, "rev-parse", "main"), main)  # the owner's main is untouched

    def test_the_scope_check_of_t02_counts_only_the_files_changed_after_its_base(self):
        self.t01_in_review()
        seen = []
        real = gr._Run.scope_check

        def spy(run):
            real(run)
            seen.append((run.base, sorted(p for _c, p in gr.GIT.changed(run.root, run.worktree, run.base)), run.nfiles))
        with mock.patch.object(gr._Run, "scope_check", spy):
            out = self.supervise(scripts(self.goal, "T-02", 2))
        self.assertEqual(out.state, "in review", out)
        [(base, changed, nfiles)] = seen
        self.assertEqual(base, self.branch_tip("T-01"))
        self.assertEqual(changed, [f"docs-parts/status-log/{self.goal}-T-02.md", "umwayi/piece2.py"])
        self.assertEqual(nfiles, 2)  # T-01's piece1.py and its status part are not counted against T-02

    def test_two_tasks_in_review_stack_the_third_on_the_latest(self):
        self.t01_in_review(3)
        out = self.supervise(scripts(self.goal, "T-02", 2))
        self.assertEqual(out.state, "in review", out)
        tip2 = self.branch_tip("T-02")
        out = self.supervise(scripts(self.goal, "T-03", 3))
        self.assertEqual(out.state, "in review", out)
        self.assertEqual(gs.read_task(self.root, self.goal, "T-03")["base"], tip2)

    def test_a_last_task_in_review_is_waiting_and_starts_nothing(self):
        self.t01_in_review(1)
        out = self.supervise(scripts(self.goal, "T-01", 1))
        self.assertEqual((out.exit, out.state, out.word), (0, "in review", "waiting"))
        self.assert_no_child()

    def test_a_missing_branch_of_the_earlier_task_is_needs_owner_and_makes_nothing(self):
        self.t01_in_review()
        with mock.patch.object(gr._Git, "branch_tip", return_value=None):
            out = self.supervise(scripts(self.goal, "T-02", 2))
        self.assertEqual((out.exit, out.state, out.reason), (3, "needs owner", "config"))
        self.assert_no_child()
        self.assertFalse(rs.git(self.root, "branch", "--list", gg.task_branch(self.goal, "T-02")))


class MergedTests(StackCase):
    def test_with_every_earlier_task_merged_t02_starts_on_main_as_before(self):
        self.t01_in_review()
        rs.git(self.root, "merge", "-q", "--ff-only", gg.task_branch(self.goal, "T-01"))
        (self.root / "README.md").write_text("root, later\n", encoding="utf-8")
        rs.git(self.root, "commit", "-q", "-am", "main moves on")
        main = rs.git(self.root, "rev-parse", "main")
        self.assertNotEqual(main, self.branch_tip("T-01"))
        out = self.supervise(scripts(self.goal, "T-02", 2))
        self.assertEqual((out.exit, out.state), (0, "in review"), out)
        self.assertEqual(self.state(self.goal, "T-01"), "merged")
        self.assertEqual(gs.read_task(self.root, self.goal, "T-02")["base"], main)
        self.assertEqual(rs.git(self.root, "rev-parse", gg.task_branch(self.goal, "T-02") + "~1"), main)

    def test_the_base_rule_with_no_earlier_task_in_review_is_main(self):
        self.goal = self.approved(2)
        self.assertIsNone(gr.stack_base_task(self.root, self.goal, "T-01"))


class HeldTests(StackCase):
    def hold(self, moves):
        self.goal = self.approved(2)
        for new, reason in moves:
            self.move(self.goal, "T-01", new, reason)
        out = self.supervise(scripts(self.goal, "T-02", 2))
        self.assert_no_child()
        self.assertEqual(self.state(self.goal, "T-02"), "queued")
        self.assertEqual(out.word, "waiting")
        self.assertIs(gr.stack_base_task(self.root, self.goal, "T-02"), False)
        direct = self.run_task(self.goal, "T-02", scripts(self.goal, "T-02", 2))
        self.assertEqual((direct.exit, direct.word), (2, "order"))
        self.assert_no_child()
        self.assertEqual(self.state(self.goal, "T-02"), "queued")
        return out

    def test_a_failed_earlier_task_holds_t02_queued(self):
        out = self.hold([("running", "start"), ("failed", "builder")])
        self.assertEqual((out.exit, out.state), (2, "failed"))

    def test_a_stopped_earlier_task_holds_t02_queued(self):
        out = self.hold([("stopped", "owner")])
        self.assertEqual((out.exit, out.state), (2, "stopped"))

    def test_a_needs_owner_earlier_task_holds_t02_queued(self):
        out = self.hold([("needs owner", "ask")])
        self.assertEqual((out.exit, out.state), (3, "needs owner"))


if __name__ == "__main__":
    unittest.main()
