"""G-0256: a task whose supervisor ended goes on from the work that is kept (goalstate.mark_lost, goalrun.lost_point).

The real supervisor with fake helpers as real child processes, in a real git root. The supervisor's death is an
exception that no handler of the supervisor catches, raised from its own sleep while a helper runs."""
import time
import unittest
from pathlib import Path

from tests.goal import runsupport as rs
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import taskqueue


class Died(BaseException):
    """The supervisor's process ended: nothing after this runs in it."""


class ResumeCase(rs.RunCase):
    def die_when(self, ready):
        # Q-0628: the death wait runs on the fake clock, which stands still while the real helper starts: the
        # supervisor's stall and timeout judges read the fake clock, so a slow machine cannot fail the wait by
        # timing. Past a real minute (a helper that never starts) the clock moves again, so a stuck run still
        # ends instead of hanging here.
        start = time.monotonic()

        def sleep(seconds):
            if ready():
                raise Died()
            if time.monotonic() - start < 60:
                self.sleep(0)
            else:
                self.sleep(seconds)
        return sleep

    def lose(self, goal, scripts, ready):
        with self.assertRaises(Died):
            self.run_task(goal, "T-01", scripts, sleep=self.die_when(ready))
        for p in self.children.procs:  # the helper dies with its supervisor here; the worktree stays
            if p.poll() is None:
                p.kill()
            p.wait()
        self.assertEqual(self.task_state(goal), ("running", "start"))  # nobody recorded the end
        lost = gs.mark_lost(self.root, when=self.when, now=self.clock(), holding=True)
        self.assertEqual(lost, [(goal, "T-01")])
        self.assertEqual(self.task_state(goal), ("queued", "resumed"))

    def tree(self, goal):
        return Path(self.port.worktree_path(self.root, goal, "T-01"))

    def roles(self):
        return [argv[5] for argv, _cwd in self.children.calls]


class ResumeTests(ResumeCase):
    def test_a_supervisor_lost_while_the_tester_ran_goes_on_with_no_second_builder_run(self):
        goal = self.approved(1)
        builder, tester, check = self.good_scripts()
        self.lose(goal, [builder, {"steps": [{"sleep": 20}], "spend": 1}], lambda: self.children.started() == 2)
        point = gr.lost_point(self.root, goal, "T-01")
        self.assertEqual((point[0], point[3]), ("commit", str(self.tree(goal))))
        out = self.run_task(goal, "T-01", [tester, check])
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        self.assertEqual(self.roles(), ["kiro-test", "claude-guide"])  # the tester and the check; no builder
        self.assertTrue(any("is kept, so no builder runs" in line for line in self.out))

    def test_a_supervisor_lost_while_the_builder_ran_runs_the_builder_again_in_its_worktree(self):
        goal = self.approved(1)
        half = {"steps": [{"write": "umwayi/piece1.py", "text": "half\n"}, {"sleep": 20}], "spend": 2}
        piece = lambda: self.tree(goal) / "umwayi" / "piece1.py"
        # its text, not its existence: a file exists for a moment before what is written to it is there
        self.lose(goal, [half], lambda: self.children.started() == 1 and piece().exists() and piece().read_text() == "half\n")
        tree = self.tree(goal)
        self.assertEqual((tree / "umwayi" / "piece1.py").read_text(), "half\n")  # what the builder had written is there
        self.assertEqual(gr.lost_point(self.root, goal, "T-01")[0], "builder")
        out = self.run_task(goal, "T-01", self.good_scripts())
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        argv, _cwd = self.children.calls[0]
        self.assertEqual((argv[5], argv[argv.index("--workdir") + 1]), ("claude-build", str(tree)))  # the same worktree
        self.assertEqual(self.roles(), ["claude-build", "kiro-test", "claude-guide"])
        self.assertTrue(any("The builder goes on in the worktree it left" in line for line in self.out))

    def test_a_builder_that_had_committed_but_was_still_running_keeps_its_commit(self):
        goal = self.approved(1)
        steps = rs.builder_steps()[:-1] + [{"sleep": 20}]  # committed, then cut before it ended
        self.lose(goal, [{"steps": steps, "spend": 2}],
                  lambda: self.children.started() == 1 and rs.git(self.tree(goal), "log", "--oneline").count("\n") >= 1)
        self.assertEqual(gr.lost_point(self.root, goal, "T-01")[0], "commit")

    def test_resumed_run_skips_the_already_committed_step_instead_of_recommitting_it(self):
        goal = self.approved(1)
        steps = rs.builder_steps()[:-1] + [{"sleep": 20}]  # the planted fault: committed, then cut before it ended
        self.lose(goal, [{"steps": steps, "spend": 2}],
                  lambda: self.children.started() == 1 and rs.git(self.tree(goal), "log", "--oneline").count("\n") >= 1)
        tree = self.tree(goal)
        head_before = rs.git(tree, "rev-parse", "HEAD")
        self.assertEqual(gr.lost_point(self.root, goal, "T-01")[0], "commit")
        tester, check = self.good_scripts()[1], self.good_scripts()[2]
        out = self.run_task(goal, "T-01", [tester, check])
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        self.assertEqual(self.roles(), ["kiro-test", "claude-guide"])  # the tester and the check; no builder
        branch = "umwayi/%s-t-01" % goal.lower()
        self.assertEqual(rs.git(self.root, "rev-parse", branch), head_before)  # no second commit
        self.assertTrue(any("is kept, so no builder runs" in line for line in self.out))

    def test_a_task_lost_before_its_worktree_was_made_starts_as_any_other(self):
        goal = self.approved(1)
        self.move(goal, "T-01", "running", "start")
        gs.mark_lost(self.root, when=self.when, now=self.clock(), holding=True)
        self.assertIsNone(gr.lost_point(self.root, goal, "T-01"))
        out = self.run_task(goal, "T-01", self.good_scripts())
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)

    def test_a_task_that_was_not_lost_has_no_lost_point(self):
        goal = self.approved(1)
        self.assertIsNone(gr.lost_point(self.root, goal, "T-01"))
        self.assertIsNone(gr.lost_point(self.root, "G-0999", "T-01"))

    def test_a_task_is_resumed_three_times_and_then_stopped_with_a_row_by_the_run_that_finds_it(self):
        goal = self.approved(2)
        for _ in range(gs.MAX_RESUMES):
            self.move(goal, "T-01", "running", "start")
            gs.mark_lost(self.root, when=self.when, now=self.clock(), holding=True)
        self.move(goal, "T-01", "running", "start")
        self.make_env([])
        out = gr.supervise(self.env, goal)
        self.assertEqual(self.task_state(goal), ("stopped", "supervisor"))
        self.assertEqual(self.children.started(), 0, out)
        rows = [r.title for r in taskqueue.list_rows(self.root) if r.status == "open"]
        self.assertIn(taskqueue.gap_title(goal, "T-01", "lost"), rows)


if __name__ == "__main__":
    unittest.main()
