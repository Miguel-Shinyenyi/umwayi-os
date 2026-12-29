"""G-0710a (E38-03, E38-04, E38-13): a builder that changed nothing was read as already_done again and again.
Fix tries run for real (fake agents as child processes, real git), as in tests/goal/test_fix_try_runner.py."""
from __future__ import annotations

import contextlib
import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, T1
from tests.test_g0706c_goalcreation import Deadlock
from umwayi import goal as gl, goalfix as gf, goallog, goalrun as gr, goalstate as gs

OVER = "Bedrock proxy: the body is over the size cap of this model (1323752 bytes, limit 512000)"
LOGGED = "Bedrock proxy refused body: status 413, 1323752 bytes, limit 512000 bytes, model openai.gpt-oss-20b-1:0"


@contextlib.contextmanager
def satisfied():
    """Every file the task lists is there and every check umwayi can run passes (what the builder's claim needs)."""
    with mock.patch.object(gr, "already_done", return_value=True), \
            mock.patch.object(gr._Run, "recorded_checks", return_value=((1, "python3 -m unittest x", "pass"),)), \
            mock.patch.object(gr, "FREE_WAIT_S", 0):
        yield


class Idle(FixCase):
    def idle_try(self, goal, steps=None):
        return self.fix(goal, [{"steps": steps or [{"exit": 0}], "spend": 1}])

    def kinds(self, goal):
        return [(e["kind"], e["data"].get("cause")) for e in self.events(goal) if e["kind"] in (gf.FIX_TRY_KIND, goallog.FREE_RESTART_KIND)]

    def builder_failed_task(self):
        """A task whose last failure is `builder` (not a tester or check failure), so a claim of "satisfied" is believed at first."""
        goal = self.approved(n=1)
        out = self.run_task(goal, T1, [{"steps": [{"exit": 1}], "spend": 1}])
        self.assertEqual(out.state, "failed", out)
        return goal


class Bound(Idle):
    def test_e38_13_already_done_free_restarts_are_bounded_per_task_across_fix_try_resets(self):
        goal = self.builder_failed_task()
        with satisfied():
            for _ in range(12):
                self.idle_try(goal)
                if self.task_state(goal)[0] == "needs owner":
                    break
        kinds = self.kinds(goal)
        self.assertEqual(self.task_state(goal), ("needs owner", "fix_cap"), kinds)
        # N-21 (Q-1904): the files are not on main and the branch holds no work, so the second answer counts: one free restart, not ALREADY_DONE_FREE
        self.assertEqual(kinds.count((goallog.FREE_RESTART_KIND, "already_done")), 1, kinds)
        self.assertEqual(gf.last_cause(self.events(goal)), "already_done", kinds)

    def test_e38_13_a_fix_try_event_does_not_reset_the_count(self):
        goal = self.builder_failed_task()
        with satisfied():
            self.idle_try(goal)
            self.idle_try(goal)
            run = gr._FixRun(self.env, goal, T1)
            self.assertEqual(run.already_done_free_runs(), 1)  # N-21: the second answer counted
            run.record_event(gf.FIX_TRY_KIND, {"try_n": 1, "result": "failed", "cause": "check_unclear"})
            self.assertEqual(run.free_restart_streak(), 0)
            self.assertEqual(run.already_done_free_runs(), 1)


class Untrusted(Idle):
    def test_e38_03_a_claim_of_satisfied_after_a_failed_check_is_not_trusted_and_the_try_counts(self):
        goal = self.failed_task()  # failed (tests): the tester called check 1 fail
        with satisfied():
            o = self.idle_try(goal)
        kinds = self.kinds(goal)
        self.assertEqual(o.word, "already_done_untrusted", o)
        self.assertEqual(kinds, [(gf.FIX_TRY_KIND, "already_done_untrusted")])
        said = "\n".join(self.out)
        self.assertIn("check 1 failed", said)
        self.assertIn("The claim is not trusted, so this fix try is counted.", said)
        self.assertNotIn("NOT counted (already_done)", said)
        self.assertEqual(gf.failed_tries(self.events(goal)), 1)


class Proxy(Idle):
    def refused(self, line):
        goal = self.builder_failed_task()
        with satisfied():
            o = self.idle_try(goal, [{"print": line}, {"print": line}, {"exit": 0}])
        self.assertEqual(o.word, "proxy_body", o)
        self.assertNotIn("already satisfied", "\n".join(self.out))

    def test_e38_04_every_call_refused_by_the_proxy_is_proxy_body_not_already_done(self):
        self.refused(OVER)

    def test_e38_04_the_proxy_log_line_is_read_too(self):
        self.refused(LOGGED)


class OnMain(Idle):
    """G-0716r (E42-04, e2e42 G-M0139 T-01: every file listed was on main and every check passed, yet the task ended fix_cap on already_done)."""

    def test_e42_04_a_satisfied_task_whose_files_are_on_main_never_reaches_fix_cap(self):
        goal = self.builder_failed_task()
        with satisfied(), mock.patch.object(gr.gg, "file_in_commit", return_value=True):
            for _ in range(8):
                self.idle_try(goal)
        self.assertEqual(self.task_state(goal)[0], "failed", self.kinds(goal))
        self.assertNotIn((gf.FIX_TRY_KIND, "already_done"), self.kinds(goal))

    def test_e42_04_files_not_on_main_still_count_toward_the_cap(self):
        goal = self.builder_failed_task()
        with satisfied(), mock.patch.object(gr.gg, "file_in_commit", return_value=False):
            for _ in range(12):
                self.idle_try(goal)
                if self.task_state(goal)[0] == "needs owner":
                    break
        self.assertEqual(self.task_state(goal), ("needs owner", "fix_cap"))


class Closing(Deadlock):
    """close_satisfied: a task whose last cause is already_done closes with no builder run unless a check failure is recorded."""

    def failed_with(self, reason):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "running", "start", when=self.when, now=self.clock())
        gs.change_state(self.root, goal, "T-01", "failed", reason, when=self.when, now=self.clock(), facts=[("cause", {"word": "already_done"})])
        return goal

    def close(self, goal, main=None):
        with mock.patch.object(gl, "_files_on_main", return_value=main), mock.patch.object(gr, "cleanup_merged", return_value="none"):
            return gl.close_satisfied(gl.make_ctx(self.root, out=lambda line: None), goal, "T-01")

    def test_e38_03_the_reason_kept_from_an_earlier_failure_does_not_stop_the_close(self):
        goal = self.failed_with("builder")
        self.assertTrue(self.close(goal, main="c" * 40))
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "merged")

    def test_e38_03_files_only_on_the_task_branch_do_not_close_the_task(self):
        """No merge happened, so no `merged (observed)`: only the tip of main proves it."""
        goal = self.failed_with("outcome")
        self.assertFalse(self.close(goal, main=None))
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "failed")

    def test_e38_03_a_failed_check_reason_is_never_closed(self):
        goal = self.failed_with("tests")
        self.assertFalse(self.close(goal, main="c" * 40))
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "failed")

    def test_e38_03_files_on_neither_main_nor_the_branch_keep_the_try(self):
        goal = self.failed_with("builder")
        self.assertFalse(self.close(goal))


if __name__ == "__main__":
    unittest.main()
