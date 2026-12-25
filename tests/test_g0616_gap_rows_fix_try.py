"""G-0616 (Modal run e2e28): five goals waited for a free gap row for the whole run with no name for who held the slots; a fix try was
announced against a held task lock; a block by rule `none` read as a rule; a check named a test module that does not exist. Real code in
planted roots; fakes only."""
from pathlib import Path
from unittest import mock

from deploy import panelstep
from tests.goal import test_g0514_no_fix_start as nf
from tests.test_g0556_gap_waits import CapFull, fill
from umwayi import gapfeed, goal as gl, goalfix, goalloop, goalpacket, goalstate as gs


class GapHolders(CapFull):
    def test_the_full_line_names_the_rows_that_hold_the_slots(self):
        goal = self.parked(self.cap_goal, "exit_code", "exit_code")
        fill(self.root, self.when)
        held = gapfeed.holders(self.root)
        self.assertEqual(len(held.split(", ")), gapfeed.MAX_OPEN)
        self.hand(goal)
        self.assertIn("held by " + held, self.out[0])

    def test_holders_of_an_empty_queue_say_none(self):
        self.assertEqual(gapfeed.holders(self.root), "none")

    def test_after_the_last_pass_the_line_says_blocked_and_who_holds_it(self):
        goal = self.parked(self.cap_goal, "exit_code", "exit_code")
        fill(self.root, self.when)
        for _ in range(gapfeed.MAX_FULL_PASSES):
            self.hand(goal)
        self.assertTrue(self.out[0].startswith("Blocked, the panel cannot free it: goal %s task T-01 waits for a gap row held by " % goal),
                        self.out)
        self.assertNotIn("Handled, no action", self.out[0])


class LoopStart(nf.NoFixStartTests):
    def test_a_held_task_lock_announces_no_start_and_says_one_line(self):
        self.failed()
        fixed = []
        with mock.patch.object(goalloop.gs, "task_free", lambda *a: False):
            self.retry(fixed)
        self.assertEqual(fixed, [])
        self.assertNotIn("starts by itself", self.text())
        self.assertEqual(len([x for x in self.out if "waits: another umwayi goal run works on it" in x]), 1, self.out)

    def test_a_missing_check_module_stops_the_try_with_the_plain_cause(self):
        self.failed()
        fixed = []
        with mock.patch.object(goalloop, "_check_module_missing", lambda ctx, g, t: "tests.nope"):
            self.retry(fixed)
        self.assertEqual(fixed, [])
        lines = [x for x in self.out if "names the module tests.nope" in x]
        self.assertEqual(len(lines), 1, self.out)
        self.assertNotIn("starts by itself", self.text())

    def test_the_module_finder_reads_the_packet_of_the_task(self):
        goal = self.failed()
        rec = gs.read_task(self.root, goal, "T-01")
        rec["packet"]["checks"] = ["python3 -m unittest tests.no_such_mod_g0616 passes"]
        with mock.patch.object(goalloop.gs, "read_task", lambda *a: rec):
            self.assertEqual(goalloop._check_module_missing(self.ctx([]), goal, "T-01"), "tests.no_such_mod_g0616")
        self.assertIsNone(goalpacket.check_module_problem(["python3 -m unittest tests.x"], ["tests/x.py"], (), lambda p: None))


class BlockedWording(nf.unittest.TestCase):
    def line(self, rule):
        b = {"type": "tool_write", "rule": rule}
        with mock.patch.object(goalfix, "earlier_failures", lambda events, n: [(1, "tool_blocked_by_rule", b)]):
            return gl._fix_blocked_line("Head", [], 1)[0]

    def test_rule_none_says_no_rule_matched(self):
        self.assertEqual(self.line("none"), "Head: a tool was blocked: tool_write: no rule matched, so the default Ask me first applies; "
                                            "the builder was told.")

    def test_a_named_rule_keeps_its_line(self):
        self.assertEqual(self.line("R-12"), "Head: a tool was blocked: tool_write by rule R-12: the builder was told.")
