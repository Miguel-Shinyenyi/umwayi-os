"""G-0674b (e2e31 rows F12, B20, B23, F13, B3, F8): the last log text faults of the loop and the container. Fakes only: planted roots, no
network, no subprocess. Research and sources: docs/research-g0674b.md."""
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import container, driver
from tests.test_g0525_stuck_tasks import Stuck
from tests.test_g0556_gap_waits import fill
from tests.test_g0663_research_parse import TODAY, TOPIC
from umwayi import gapfeed, goal as gl, goalloop, goalrun as gr, research, switches

T0 = 1_800_000_000


class OneItemGrammar(unittest.TestCase):
    def test_one_stored_item_is_not_said_as_1_items(self):
        with tempfile.TemporaryDirectory() as d:
            said = []
            one = "- https://docs.github.com/en/actions/using-workflows - workflows run jobs\n"
            ok = research.collect(Path(d), TOPIC, TODAY, lambda r, n, p: one, ["u-codex"], out=said.append, environ={})
            self.assertTrue(ok)
        lines = [s for s in said if "stored" in s]
        self.assertTrue(lines and all("1 item stored" in s and "1 items" not in s for s in lines), said)


class PlanLockHolder(unittest.TestCase):
    def test_the_holder_writes_its_id_and_the_busy_line_names_it(self):
        with tempfile.TemporaryDirectory() as d:
            ctx = types.SimpleNamespace(root=Path(d))
            self.assertIsNone(gr.plan_lock_holder(d))
            with gr.plan_lock(d):
                pid, age = gr.plan_lock_holder(d)
                self.assertEqual(pid, os.getpid())
                self.assertEqual(goalloop._plan_holder_text(ctx), ", held by this process")
                with mock.patch.object(os, "getpid", lambda: 1):
                    self.assertRegex(goalloop._plan_holder_text(ctx), r", held by process \d+ for \d+ s")

    def test_a_record_that_cannot_be_read_adds_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".umwayi").mkdir()
            (Path(d) / gr.PLAN_LOCK_REL).write_text("junk", encoding="utf-8")
            self.assertIsNone(gr.plan_lock_holder(d))
            self.assertEqual(goalloop._plan_holder_text(types.SimpleNamespace(root=Path(d))), "")


class HaltedWaitsAreThePanels(Stuck):
    def setUp(self):
        super().setUp()
    def owner(self):
        return goalloop.waiting_for_owner(gl.make_ctx(self.root, out=lambda line: None))

    def handled(self):
        return goalloop.handled_lines(gl.make_ctx(self.root, out=lambda line: None))

    def test_a_failed_task_with_no_free_gap_row_is_handled_not_an_owner_step(self):
        goal = self.g_approved()
        self.fail_task(goal, "scope")
        # G-0677r (RC9), on purpose: this root is in shadow mode, so a failed task is the panel's even before the wait is recorded (`goal.shadow_failed`)
        self.assertEqual([l for l in self.owner() if "is failed (scope)" in l], [])
        with mock.patch.object(gapfeed, "shadow_on_root", lambda r: False):  # G-0683 (guide G-0394 ask 5): the empty list is the shadow rule, not an empty fixture
            self.assertTrue([l for l in self.owner() if "is failed (scope)" in l], "outside shadow mode the same failed task is an owner step")
        self.assertTrue([l for l in self.handled() if goal in l and "the panel holds it" in l], self.handled())
        fill(self.root, self.when)
        self.assertIsNone(gapfeed.feed_failed(self.root, goal, "T-01", "scope", False, self.when))
        self.assertIn("waits for a free gap row", gl.failed_wait(self.root, goal, "T-01", "failed", "scope"))
        self.assertEqual([l for l in self.owner() if goal in l], [])
        self.assertTrue([l for l in self.handled() if goal in l and "waits for a free gap row" in l], self.handled())

    def test_other_states_and_reasons_have_no_such_wait(self):
        self.assertIsNone(gl.failed_wait(self.root, "G-M0001", "T-01", "stopped", "scope"))
        self.assertIsNone(gl.failed_wait(self.root, "G-M0001", "T-01", "failed", "money"))


class GapWaitOnce(Stuck):
    def block(self, st, holders):
        said = []
        ctx = types.SimpleNamespace(root=Path(self.root), now=T0, say=lambda *lines: said.extend(lines))
        goalloop._say_block(ctx, st, "handled", "Handled, no action for you",
                            (f"goal G-1 task T-01 (x): waits for a free gap row (5 of 5 open, held by {holders})",))
        return said

    def test_a_change_of_holders_alone_does_not_say_the_block_again(self):
        st = types.SimpleNamespace()
        goalloop._LAST_SAID.clear()
        first = self.block(st, "Q-1, Q-2")
        second = self.block(st, "Q-3, Q-4")
        self.assertEqual(len(first), 2, first)
        self.assertEqual(second, ["Handled, no action for you: unchanged (1 items)"], second)

    def test_the_gate_line_of_a_gap_wait_is_said_once_for_a_task(self):
        m = goalloop._GAP_WAIT_LINE.search("Handled, no action for you: goal G-M0011 task T-01 waits for a free gap row (5 of 5 open, held by Q-1).")
        self.assertEqual(m.groups(), ("G-M0011", "T-01"))


class SliceSummary(unittest.TestCase):
    def test_the_line_names_module_goals_order_and_pull_requests(self):
        rows = [("G-1", {"merged": 2}, 12), ("G-2", {"queued": 1, "running": 1}, None)]
        line = goalloop.summary_line("Shadow mode", rows, {"G-2": "G-1"})
        self.assertEqual(line, "Loop: slice summary: module Shadow mode; 2 goals, from the core up: G-1 (2 merged; pull request #12); "
                               "G-2 (1 queued, 1 running; no pull request) after G-1.")
        self.assertIn("no current module; 1 goal,", goalloop.summary_line(None, rows[:1], {}))

    def test_it_is_said_once_per_loop_run_and_never_when_no_goal_is_approved(self):
        said = []
        st = goalloop._State()
        ctx = types.SimpleNamespace(root=Path("/nonexistent-g0674b"), say=said.append, now=T0, shared=False)
        goalloop._slice_summary(ctx, st)
        self.assertEqual(said, [])
        with mock.patch.object(goalloop, "summary_line", return_value="Loop: slice summary: x"), \
                mock.patch.object(goalloop.gs, "view", return_value={"G-1": types.SimpleNamespace(approved=True, stopped=None, tasks={})}), \
                mock.patch.object(goalloop.goalfiles, "order_map", return_value={}), mock.patch.object(gl, "_main_module", return_value=None):
            goalloop._slice_summary(ctx, st)
            goalloop._slice_summary(ctx, st)
        self.assertEqual(said.count("Loop: slice summary: x"), 1)


class SigninOnce(unittest.TestCase):
    project = types.SimpleNamespace(id="toy")

    def lines(self, states, said):
        out = []
        container.signin_lines(self.project, states, {}, out.append, said=said)
        return out

    def test_the_late_pass_prints_only_what_is_new_or_changed(self):
        states = {"claude": True, "codex": True, "vibe": True, "grok": False}
        got = self.lines(states, {"claude": True, "codex": False, "grok": False})
        self.assertEqual(got, ["project toy: Sign-in check: codex signed in", "project toy: Sign-in check: vibe signed in"])

    def test_with_no_early_record_every_line_is_printed(self):
        self.assertEqual(len(self.lines({"claude": True, "codex": True}, None)), 2)
        self.assertEqual(len(self.lines({"claude": True}, {})), 1)

    def test_the_driver_hands_its_early_states_to_the_pass(self):
        seen = {}
        d = driver.Driver.__new__(driver.Driver)
        d.environ, d.p, d.out = {driver.SIGNIN_ENV: "claude=1,codex=0"}, self.project, lambda line: None
        d.signin_marks(marks=lambda *a, **k: seen.update(k) or [], probe_of=lambda *a, **k: (lambda cli: None))
        self.assertEqual(seen["said"], {"claude": True, "codex": False})


class SwitchLinesOnce(unittest.TestCase):
    def test_a_second_print_of_the_same_line_is_dropped(self):
        out, said = [], set()
        text = switches.line("session_probe", False, "toy", 3)
        self.assertTrue(switches.say_once(said, out.append, text))
        self.assertFalse(switches.say_once(said, out.append, text))
        self.assertTrue(switches.say_once(said, out.append, switches.first_line({})))
        self.assertEqual(len(out), 2)


if __name__ == "__main__":
    unittest.main()
