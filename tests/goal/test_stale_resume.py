"""G-0091: after yes to a stale stop, a task whose branch holds its commit and has a clean worktree merges main and goes to
its checks with no builder run. Every other stale task takes the path it took before."""
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import goal as gl
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import kill

BRANCH = "umwayi/g-0001-t-01"


class StaleCase(cs.CmdCase):
    def setUp(self):
        super().setUp()
        (self.root / "tools").mkdir(exist_ok=True)
        (self.root / "tools" / "merge_main.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
        rs.git(self.root, "add", "tools/merge_main.py")
        rs.git(self.root, "commit", "-q", "-m", "the merge tool")
        self.merges = []

    def tool(self, code=0):
        """A merge tool double: exit 0 merges the local main into the worktree's branch; another code changes nothing."""
        def merge_main(worktree, environ):
            self.merges.append(worktree)
            if code == 0:
                rs.git(worktree, "merge", "-q", "--no-ff", "-m", "merge main", "main")
            return code
        return merge_main

    def advance_main(self, name="NEW.md"):
        (self.root / name).write_text("new on main\n", encoding="utf-8")
        rs.git(self.root, "add", name)
        rs.git(self.root, "commit", "-q", "-m", "main moved")
        return rs.git(self.root, "rev-parse", "main")

    def stale_task(self):
        """The builder commits, the merge tool fails: needs owner (stale)."""
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", self.good_scripts(), merge_main=self.tool(3))
        self.assertEqual((out.state, out.reason), ("needs owner", "stale"), out)
        self.merges.clear()
        return goal

    def yes(self, goal):
        self.out.clear()
        self.assertEqual(self.call("answer", goal, "T-01", "yes"), 0, self.err)
        return "\n".join(self.out)

    def run_goal(self, goal, scripts, code=0):
        c = self.ctx(scripts, merge_main=self.tool(code))
        return gl.dispatch(c, cs.ARGS["run"](goal))

    def checks_only(self):
        return [{"steps": rs.tester_steps(), "spend": 4}, {"steps": rs.check_steps(), "spend": 3}]

    def started_roles(self):
        """The roles of every child ever started for the task, from its event log."""
        data = gs.events_path(self.root, "G-0001", "T-01").read_bytes()
        return [e["data"]["role"] for e in gr.goallog.read(data)[0] if e["kind"] == "started"]

    def needs_owner_reasons(self):
        return [a.split("(reason ")[1].split(")")[0] for a in self.logbook_kinds() if " to needs owner (reason " in a]

    def worktree(self, goal):
        return Path(self.port.worktree_path(self.root, goal, "T-01"))


class ResumeTests(StaleCase):
    def test_yes_and_a_run_reach_in_review_with_no_new_builder_run(self):
        goal = self.stale_task()
        built = rs.git(self.root, "rev-parse", BRANCH)
        self.yes(goal)
        self.assertEqual(self.run_goal(goal, self.checks_only()), 0, self.err)
        self.assertEqual(self.task_state(goal), ("in review", "checked"))
        # 2026-12-13: one more run than before, the guide's final look at the tester's evidence (the owner's word).
        self.assertEqual(self.children.started(), 3)
        self.assertEqual(self.started_roles(), ["builder", "tester", "check", "check"])
        rs.git(self.root, "merge-base", "--is-ancestor", built, BRANCH)

    def test_main_is_merged_before_the_tester_and_no_other_stop_is_recorded(self):
        goal = self.stale_task()
        main = self.advance_main()
        self.yes(goal)
        seen = []
        real = gr.tester_prompt

        def spy(packet, branch, tip, nonce, **kw):
            rs.git(self.root, "merge-base", "--is-ancestor", main, tip)  # raises when main is not in the tester's commit
            seen.append((len(self.merges), self.children.started(), tip, kw["diff"]))
            return real(packet, branch, tip, nonce, **kw)
        with mock.patch.object(gr, "tester_prompt", spy):
            self.assertEqual(self.run_goal(goal, self.checks_only()), 0, self.err)
        [(merges, started, tip, diff)] = seen
        self.assertEqual((merges, started), (1, 0))
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["tip"], tip)
        self.assertNotIn("NEW.md", diff[2])
        self.assertEqual(self.needs_owner_reasons(), ["stale"])

    def test_a_commit_of_main_that_the_owner_merged_by_hand_is_not_the_builders_work(self):
        goal = self.stale_task()
        built = rs.git(self.root, "rev-parse", BRANCH)
        self.advance_main()
        rs.git(self.worktree(goal), "merge", "-q", "--no-ff", "-m", "by hand", "main")
        self.yes(goal)
        self.assertEqual(self.run_goal(goal, self.checks_only()), 0, self.err)
        self.assertEqual(self.task_state(goal), ("in review", "checked"))
        self.assertNotEqual(gs.read_task(self.root, goal, "T-01")["tip"], built)

    def test_a_merge_tool_that_fails_again_keeps_the_commit_for_the_next_yes(self):
        goal = self.stale_task()
        built = rs.git(self.root, "rev-parse", BRANCH)
        self.yes(goal)
        self.assertEqual(self.run_goal(goal, [], code=3), 3, self.err)
        self.assertEqual(self.task_state(goal), ("needs owner", "stale"))
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["tip"], built)
        self.assertEqual(self.children.started(), 0)
        self.yes(goal)
        self.assertEqual(self.run_goal(goal, self.checks_only()), 0, self.err)
        self.assertEqual(self.task_state(goal), ("in review", "checked"))

    def test_the_yes_message_does_not_say_start_over_or_leftover(self):
        goal = self.stale_task()
        text = self.yes(goal)
        self.assertIn("No builder runs", text)
        self.assertIn("Budget of the rerun:", text)
        self.assertNotIn("starts the task over", text)
        self.assertNotIn("leftover", text)

    def test_the_kill_switch_starts_no_helper_and_no_merge_tool(self):
        goal = self.stale_task()
        self.yes(goal)
        kill.turn_on(self.root, self.when)
        self.assertEqual(self.run_goal(goal, self.checks_only()), 3)
        self.assertEqual((self.children.started(), self.merges), (0, []))
        out = self.run_task(goal, "T-01", self.checks_only(), merge_main=self.tool())  # past the command's own check
        self.assertEqual(out.exit, 3, out)
        self.assertEqual((self.children.started(), self.merges), (0, []))
        self.assertEqual(self.task_state(goal), ("queued", "answered"))


class ExistingPathTests(StaleCase):
    def assert_leftover(self, goal):
        self.assertEqual(self.run_goal(goal, self.checks_only()), 3, self.err)
        self.assertEqual(self.task_state(goal), ("needs owner", "leftover"))
        self.assertEqual((self.children.started(), self.merges), (0, []))

    def test_a_stale_stop_before_any_commit_runs_the_builder(self):
        goal = self.approved(1)
        first = rs.git(self.root, "rev-parse", "main")
        ahead = self.advance_main()
        rs.git(self.root, "update-ref", "refs/remotes/origin/main", ahead)
        rs.git(self.root, "reset", "-q", "--hard", first)
        out = self.run_task(goal, "T-01", self.good_scripts(), merge_main=self.tool())
        self.assertEqual((out.state, out.reason), ("needs owner", "stale"), out)
        self.assertIn("the builder starts the task over", self.yes(goal))
        rs.git(self.root, "merge", "-q", "--ff-only", ahead)
        self.assertEqual(self.run_goal(goal, self.good_scripts()), 0, self.err)
        # 2026-12-13: one more run than before, the guide's final look at the tester's evidence (the owner's word).
        self.assertEqual(self.started_roles(), ["builder", "tester", "check", "check"])
        self.assertEqual(self.children.started(), 4)

    def assert_cleared(self, goal):
        # G-0681a (on purpose): the start clears the task's own leftover tree by itself (clean: removed; changes: saved beside the task
        # file first), so the run no longer stops as leftover for an owner step. No helper starts: the checks-only scripts have no builder.
        self.run_goal(goal, self.checks_only())
        self.assertNotEqual(self.task_state(goal), ("needs owner", "leftover"), self.err)
        self.assertTrue(any("its own worktree left over" in line for line in self.out), self.out)

    def test_a_branch_with_no_commit_of_its_own_takes_the_existing_path(self):
        goal = self.stale_task()
        rs.git(self.worktree(goal), "reset", "-q", "--hard", gs.read_task(self.root, goal, "T-01")["base"])
        self.assertIn("starts the task over", self.yes(goal))
        self.assert_cleared(goal)

    def test_a_dirty_worktree_takes_the_existing_path_and_the_file_is_unchanged(self):
        goal = self.stale_task()
        dirty = self.worktree(goal) / "umwayi" / "piece1.py"
        dirty.write_text("x = 2  # not committed\n", encoding="utf-8")
        self.assertIn("leftover", self.yes(goal))
        self.assert_cleared(goal)
        # the file is not lost: it is saved whole beside the task file
        folder = gs.goal_dir(self.root, goal)
        self.assertIn("x = 2  # not committed", next(folder.glob("T-01.outside*.patch")).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
