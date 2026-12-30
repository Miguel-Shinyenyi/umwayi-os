"""G-0702a (e2e36 lines 1135-1386: E36-09): a fix try that ends for an uncounted cause (already_done, tool_blocked_by_rule, check_unclear,
main_behind_origin) started again by itself without end, and every start reserved the per run cap. One ledger over all of them: the first
FREE_RESTARTS ends in a row are free, with a doubling wait; the next is a failed try, so the cap of fix tries ends the loop."""
from __future__ import annotations

import unittest
from unittest import mock

from tests.goal.test_fix_try_runner import FixCase, T1
from umwayi import goalfix as gf, goallog, goalrun as gr, goalstate as gs


def refused(word):
    def go(self):
        raise gr._Done(gr.Outcome(3, "failed", "tests", word))
    return go


class FreeRestarts(FixCase):
    def log(self, goal):
        return goallog.read(gs.events_path(self.root, goal, T1).read_bytes())[0]

    def kinds(self, goal):
        return [(e["kind"], e["data"].get("cause")) for e in self.log(goal) if e["kind"] in ("fix_try", goallog.FREE_RESTART_KIND)]

    def one(self, goal, word):
        self.make_env([])
        with mock.patch.object(gr._FixRun, "go_fix", refused(word)):
            return gr.run_fix_try(self.env, goal, T1)

    def test_an_uncounted_cause_is_free_three_times_then_counts(self):
        goal = self.failed_task()
        for word in ("tool_blocked_by_rule", "check_unclear", "main_behind_origin"):
            self.assertEqual(self.one(goal, word).word, word)
        self.assertEqual([k for k, _ in self.kinds(goal)], [goallog.FREE_RESTART_KIND] * gr.FREE_RESTARTS)
        self.out.clear()
        o = self.one(goal, "check_unclear")
        self.assertEqual(o.state, "failed", o)
        self.assertEqual(self.kinds(goal)[-1], ("fix_try", "check_unclear"))
        self.assertIn(f"free restarts {gr.FREE_RESTARTS} of {gr.FREE_RESTARTS} (check_unclear), this try is counted", "\n".join(self.out))
        self.assertEqual(gf.failed_tries(self.log(goal)), 1)

    def test_the_cap_ends_a_task_that_restarts_for_ever(self):
        goal = self.failed_task()
        for _ in range(gr.FREE_RESTARTS * 4):
            self.one(goal, "tool_blocked_by_rule")
            if self.task_state(goal) == ("needs owner", "fix_cap"):
                break
        else:
            self.fail(f"never ended {self.task_state(goal)} {self.kinds(goal)}")
        self.assertEqual(gf.failed_tries(self.log(goal)), gf.MAX_TRIES)

    def test_the_wait_doubles(self):
        goal = self.failed_task()
        waits, slept = [], []
        self.make_env([])
        self.env.sleep = slept.append
        with mock.patch.object(gr._FixRun, "go_fix", refused("already_done")):
            for _ in range(gr.FREE_RESTARTS):
                gr.run_fix_try(self.env, goal, T1)
                waits.append(gr.free_wait_left(self.env.root, goal, T1, self.env.now()))
        self.assertEqual(slept, [])  # Q-1942: the lane does not sleep, the task carries the back-off
        self.assertEqual(waits, [gr.FREE_WAIT_S * 2 ** i for i in range(gr.FREE_RESTARTS)])

    def test_a_usage_limit_end_is_never_turned_into_a_counted_failed_try(self):
        """Q-1457 (was a membership check of FREE_NOT_RESTARTS): drive run_fix_try past the free count. A usage limit end makes no free restart
        and no failed try (owner: swaps only on usage limits). The control, a non limit cause that does count, is the first test of this class."""
        goal = self.failed_task()
        for _ in range(gr.FREE_RESTARTS + 2):
            self.assertEqual(self.one(goal, "usage_limit").word, "usage_limit")
        self.assertEqual(self.kinds(goal), [])
        self.assertEqual(gf.failed_tries(self.log(goal)), 0)

    def test_a_kill_or_a_passed_try_is_no_restart(self):
        goal = self.failed_task()
        self.one(goal, "kill_switch")
        self.assertEqual(self.kinds(goal), [])


if __name__ == "__main__":
    unittest.main()
