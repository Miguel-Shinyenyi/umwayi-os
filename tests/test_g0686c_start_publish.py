"""G-0686c (e2e34 fixes: start, publish, merge and CI steps in shadow mode). Fakes only: no network, no subprocess, no helper.

R3-01 the pull request words in shadow mode, R3-02 the slice end line, R3-06 one publisher per task, R3-07 the panel waits for the
checks, R2-07 the start clears its own leftover also when the cap or an unlisted folder is in the same list, R3-05 the panel's yes
frees a worktree first, R1-21 a stale task lock, R2-09 one halt rule, R2-25 the Parallel line, R1-19 a stuck goal holds no file,
R2-21 and R1-20 goals of another module fill no slot."""
import fcntl
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver
from umwayi import goal as gl, goalfiles, goalgit as gg, goalloop, goalrun as gr, goalstate as gs, goalsync
from umwayi.errors import UmwayiError


class Done(Exception):
    pass


class ShadowWordsTests(unittest.TestCase):
    def test_r3_01_a_shadow_run_names_the_panel_as_the_merger(self):
        ctx = types.SimpleNamespace(root="r")
        with mock.patch.object(gl, "_shadow_run", return_value=True):
            self.assertEqual(gl._who_merges(ctx, "only you merge it."), "The panel merges it after CI and the checks pass.")
        with mock.patch.object(gl, "_shadow_run", return_value=False):
            self.assertEqual(gl._who_merges(ctx, "only you merge it."), "only you merge it.")

    def test_r3_02_the_slice_end_line_names_the_pull_request_opened_in_the_slice(self):
        text = goalloop.slice_end_text(0, 589, 0, 13, opened=(("G-M0090", "T-01"),))
        self.assertNotIn("no PR because", text)
        self.assertTrue(text.startswith("Slice end: opened the pull request of goal G-M0090 task T-01"), text)
        self.assertIn("13 wait for gap rows", text)
        self.assertEqual(goalloop.slice_end_text(0, 747, 3, 2), "Slice end: no PR because: 3 task(s) wait for your answer at ask; 2 wait for gap rows")


class PublishClaimTests(unittest.TestCase):
    def test_r3_06_a_second_publisher_of_one_task_finds_the_claim_held(self):
        with tempfile.TemporaryDirectory() as d:
            with goalsync.publish_claim(d, "G-0001", "T-01") as first:
                self.assertTrue(first)
                with goalsync.publish_claim(d, "G-0001", "T-01") as second:
                    self.assertFalse(second)
                with goalsync.publish_claim(d, "G-0001", "T-02") as other:
                    self.assertTrue(other, "another task is not held")
            with goalsync.publish_claim(d, "G-0001", "T-01") as again:
                self.assertTrue(again, "the claim ends with its holder")

    def test_r3_06_auto_publish_stays_quiet_when_the_claim_is_held(self):
        said, pushed = [], []
        ctx = types.SimpleNamespace(root="r", say=said.append, warn=said.append)
        view = types.SimpleNamespace(stopped=False, tasks={"T-01": types.SimpleNamespace(state="in review")})

        class Claim:
            def __init__(self, mine):
                self.mine = mine

            def __enter__(self):
                return self.mine

            def __exit__(self, *a):
                return False

        with mock.patch.object(gl.gs, "view", return_value={"G-0001": view}), mock.patch.object(gl.gs, "read_goal", return_value={}), \
                mock.patch("umwayi.goalcombine.is_combined", return_value=False), \
                mock.patch("umwayi.goalpush.origin_repo", return_value="o/r"), \
                mock.patch.object(gl, "_published", return_value=False), \
                mock.patch.object(gl, "_publish_checked", side_effect=lambda *a: pushed.append(a) or (gl.OK, None)), \
                mock.patch.object(goalsync, "publishing", return_value=Claim(True)), \
                mock.patch.object(goalsync, "publish_claim", return_value=Claim(False)):
            gl.auto_publish(ctx, "G-0001")
        self.assertEqual((said, pushed), ([], []))


class WaitForChecksTests(unittest.TestCase):
    def driver(self, left_s):
        said, clock = [], [1000.0]
        d = types.SimpleNamespace(root="r", out=said.append, p=types.SimpleNamespace(id="self"), mono=lambda: clock[0],
                                  _slice_deadline=None if left_s is None else 1000.0 + left_s)
        d.sleep = lambda s: clock.__setitem__(0, clock[0] + s)
        d.ci_wait_cap = lambda: driver.CI_WAIT_MAX_S  # N-11: the stand-in has no CI history, so the flat cap
        return d, said

    def test_r3_07_the_panel_waits_while_slice_time_is_left_and_goes_on_when_the_checks_end(self):
        d, said = self.driver(589)
        answers = iter([True, True, False])
        self.assertFalse(driver.Driver.wait_for_checks(d, 569, lambda root, n: next(answers)))
        self.assertIn("waiting for the checks of pull request #569", said[0])
        self.assertIn("ended after 90 s", said[-1])

    def test_r3_07_no_wait_without_a_deadline_or_near_the_end(self):
        d, said = self.driver(30)
        self.assertTrue(driver.Driver.wait_for_checks(d, 569, lambda root, n: True))
        self.assertEqual(said, [])
        d2, _ = self.driver(None)
        self.assertTrue(driver.Driver.wait_for_checks(d2, 569, lambda root, n: True))

    def test_r3_07_the_wait_has_a_limit_and_the_pull_request_is_passed_over_after_it(self):
        d, said = self.driver(5000)
        d._something_waits, d.open_pull_numbers = (lambda: False), (lambda: {"pr:7"})  # N-07: the cap ends the wait only while other work can start
        self.assertTrue(driver.Driver.wait_for_checks(d, 569, lambda root, n: True))
        self.assertIn("cap of 600 s", said[-1])


class StartLeftoverTests(unittest.TestCase):
    def run_start(self, found_first, free=lambda root: [], shadow=False):
        said, calls = [], {"n": 0}

        def start_check(root, goal, task):
            calls["n"] += 1
            if calls["n"] == 1:
                raise gg.Refused("leftover", found_first)
            return "BASE"

        def finish(cause):
            raise Done(cause)

        ns = types.SimpleNamespace(root="r", goal="G-0001", task="T-01", say=said.append, finish=finish, task_or_none=lambda: "T-01",
                                   clear_own_leftover=mock.Mock(return_value=True), park_leftover_branch=mock.Mock(return_value=False),
                                   say_sweep=lambda n: said.append(gr.WORKTREE_SWEEP_LINE.format(n=n)))  # G-0697a: the member check_start calls
        ns.check_start = lambda **kw: gr._Run.check_start(ns, **kw)
        with mock.patch.object(gg, "start_check", start_check), mock.patch.object(gr, "free_worktrees", free), \
                mock.patch.object(gr, "_shadow_root", return_value=shadow):
            try:
                out = ns.check_start()
            except Done as d:
                out = ("finished", str(d))
        return out, said, ns

    def test_r2_07_a_leftover_mixed_with_the_cap_is_swept_then_cleared_by_the_start(self):
        found = [("folder", "/w/g-0001-t-01"), ("task-branch", "umwayi/g-0001-t-01"), ("cap", "8")]
        out, said, ns = self.run_start(found, free=lambda root: [("G-0002", "T-01")])
        self.assertEqual(out, "BASE")
        self.assertTrue(any("given back" in s for s in said), said)

    def test_r2_07_the_own_part_of_a_mixed_list_is_what_the_start_clears(self):
        found = [("folder", "/w/g-0001-t-01"), ("cap", "8")]
        out, said, ns = self.run_start(found)
        self.assertEqual(out, "BASE")
        ns.clear_own_leftover.assert_called_once_with([("folder", "/w/g-0001-t-01")])

    def test_r2_07_what_is_left_says_no_person_step_in_shadow_mode(self):
        out, said, ns = self.run_start([("task-file", "other")], shadow=True)
        self.assertEqual(out[0], "finished")
        self.assertTrue(any("nothing is asked of you" in s for s in said), said)
        self.assertFalse(any("git worktree remove" in s for s in said), said)


class PanelYesTests(unittest.TestCase):
    def test_r3_05_a_yes_frees_a_worktree_first_and_never_answers_a_start_that_cannot_happen(self):
        ctx = types.SimpleNamespace(root="r", say=mock.Mock())
        with mock.patch.object(gl, "_cannot_start_now", side_effect=["worktree_cap", None]), \
                mock.patch.object(gr, "free_worktrees", return_value=[("G-0002", "T-01")]) as free:
            gl._free_for_yes(ctx, "G-0001", "T-01")
        free.assert_called_once()
        with mock.patch.object(gl, "_cannot_start_now", return_value="worktree_cap"), mock.patch.object(gr, "free_worktrees", return_value=[]):
            with self.assertRaises(gl.Refused):
                gl._free_for_yes(ctx, "G-0001", "T-01")
        with mock.patch.object(gl, "_cannot_start_now", return_value=None), mock.patch.object(gr, "free_worktrees") as free:
            gl._free_for_yes(ctx, "G-0001", "T-01")
        free.assert_not_called()


class StaleLockTests(unittest.TestCase):
    def test_r1_21_a_lock_whose_holder_is_gone_is_released_with_one_line(self):
        with tempfile.TemporaryDirectory() as d:
            gs.take_stale_releases()
            path = Path(d) / gs.task_lock_rel("G-0001", "T-01")
            path.parent.mkdir(parents=True)
            path.write_text("999999999\n", encoding="ascii")
            held = os.open(path, os.O_RDWR)
            fcntl.flock(held, fcntl.LOCK_EX)  # a flock that a process which is gone cannot hold: an inherited one
            try:
                with gs.task_lock(d, "G-0001", "T-01"):
                    pass
            finally:
                os.close(held)
            lines = gs.take_stale_releases()
            self.assertEqual(len(lines), 1)
            self.assertIn("goal G-0001 task T-01", lines[0])
            self.assertEqual(gs.take_stale_releases(), [])

    def test_r1_21_a_live_holder_still_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            gs.take_stale_releases()
            with gs.task_lock(d, "G-0001", "T-01"):
                with self.assertRaises(gs.GoalLockBusy):
                    with gs.task_lock(d, "G-0001", "T-01"):
                        pass
            self.assertEqual(gs.take_stale_releases(), [])


class FilesAndLaneTests(unittest.TestCase):
    def view(self, *states):
        return types.SimpleNamespace(tasks={f"T-{i + 1:02d}": types.SimpleNamespace(state=s) for i, s in enumerate(states)})

    def test_r1_19_a_goal_whose_next_task_has_no_budget_left_holds_no_file(self):
        with mock.patch.object(gr, "task_budget_spent", return_value=True):
            self.assertTrue(goalfiles.goal_stuck("r", "G-0001", self.view("queued")))
            self.assertFalse(goalfiles.goal_stuck("r", "G-0001", self.view("running", "queued")), "a running task holds")
        with mock.patch.object(gr, "task_budget_spent", return_value=False):
            self.assertFalse(goalfiles.goal_stuck("r", "G-0001", self.view("queued")))
        self.assertTrue(goalfiles.goal_stuck("r", "G-0001", self.view("failed")))

    def test_r2_21_r1_20_goals_of_another_module_fill_no_slot_of_this_module(self):
        row_a = types.SimpleNamespace(id="Q-A0001", title="Shadow: x", recommendation="")
        row_b = types.SimpleNamespace(id="Q-A0002", title="Other: y", recommendation="")
        ctx = types.SimpleNamespace(root="r")
        with mock.patch.object(gl, "_main_module", return_value="Shadow mode"), \
                mock.patch.object(goalloop.taskqueue, "list_rows", return_value=[row_a, row_b]), \
                mock.patch.object(gl, "_row_goals", return_value={"Q-A0001": [("G-0001", {})], "Q-A0002": [("G-0002", {})]}):
            self.assertEqual(goalloop._other_module_goals(ctx), {"G-0002"})
        with mock.patch.object(gl, "_main_module", return_value=None):
            self.assertEqual(goalloop._other_module_goals(ctx), set())
        with mock.patch.object(gl, "_main_module", side_effect=UmwayiError("x")):
            self.assertEqual(goalloop._other_module_goals(ctx), set())


class HaltAndParallelTests(unittest.TestCase):
    def test_r2_25_the_parallel_line_waits_in_the_state_until_the_start_began(self):
        said = []
        ctx = types.SimpleNamespace(root="r", say=said.append, when="d")
        st = goalloop._State()
        views = {"G-0002": types.SimpleNamespace(stopped=False, tasks={"T-01": types.SimpleNamespace(state="running")})}
        with mock.patch.object(goalloop.gs, "view", return_value=views):
            goalloop._note_parallel(ctx, st, "G-0001", "T-01")
        self.assertEqual(said, [], "the pick says nothing: the start may still end as leftover")
        self.assertIn("builds beside goal G-0002 task T-01", st.parallel[("G-0001", "T-01")])

    def test_r2_09_a_halted_goal_with_fix_tries_left_does_not_say_nothing_more_starts(self):
        said = []
        ctx = types.SimpleNamespace(root="r", say=said.append, warn=said.append, when="d")
        st = mock.Mock(note_once=lambda c, key, text: said.append(text))
        task = {"id": "T-01", "state": "failed", "reason": "builder"}
        with mock.patch.object(goalloop, "_tasks_of_open_goal", return_value=[task]), mock.patch.object(goalloop.gs, "list_goals", return_value=["G-0001"]), \
                mock.patch.object(goalloop.gr, "start_past", return_value=(False, ("x", "T-01", "failed", "builder"))), \
                mock.patch.object(goalloop, "_feed_stuck"), mock.patch.object(goalloop, "_close_stale"), \
                mock.patch.object(goalloop.gl, "_events", return_value=([], None)), \
                mock.patch("umwayi.goalfix.failed_tries", return_value=1):
            goalloop._end_all(ctx, st)
        self.assertEqual(len(said), 1, said)
        self.assertIn("Its fix try 2 of", said[0])
        self.assertNotIn("Nothing more of goal", said[0])


if __name__ == "__main__":
    unittest.main()
