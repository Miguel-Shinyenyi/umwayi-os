"""n34 (Q-1930, e2e56: the drain came with 1240 s of loop time left and `build_may_start` refused every new build, so queued docs tasks, which
need 240 s, waited). A short docs or tests task starts after the drain when the loop's own time holds its floor plus `goalfix.END_MARGIN_S`.
It sits next to the Q-1442 fix try exception (`tests.test_g0705f_loop.FixTryAfterTheSignal`). Each test fails on the code before."""
import contextlib
import types
import unittest
from unittest import mock

from tests.test_g0687c_partials import PassHarness
from umwayi import goal as gl, goalfix, goalloop, goalrun as gr

DOCS = ["docs/a.md", "tests/test_x.py"]
CODE = ["docs/a.md", "umwayi/x.py"]
FLOOR = goalloop.SHORT_BUILD_START_S
MARGIN = goalfix.END_MARGIN_S
DRAIN = (goalloop.OK, goalloop.DRAIN_LINE)


class GateTests(unittest.TestCase):
    def setUp(self):
        goalloop._DRAIN.set()
        self.addCleanup(goalloop._DRAIN.clear)

    def may(self, left, files, what="build"):
        said = []
        with mock.patch.object(goalloop, "_build_left", return_value=left), mock.patch.object(goalloop, "_RUNS", []), \
                mock.patch.object(goalloop, "_HIST_ROOT", [None]):
            return goalloop.build_may_start(said.append, what, floor=goalloop.build_start_floor(files), files=files), said

    def test_a_short_task_starts_after_the_drain_with_1240_s_left(self):
        ok, said = self.may(1240, DOCS)
        self.assertTrue(ok, said)  # old code: TypeError (no files argument), and before that False with NO_NEW_LINE

    def test_the_edge_is_the_floor_plus_the_margin(self):
        self.assertTrue(self.may(FLOOR + MARGIN, DOCS)[0])
        ok, said = self.may(FLOOR + MARGIN - 1, DOCS)
        self.assertFalse(ok)
        self.assertEqual(said, [goalloop.NO_NEW_LINE])

    def test_a_task_with_code_files_or_no_files_stays_refused(self):
        for files in (CODE, [], None):
            ok, said = self.may(99999, files)
            self.assertFalse(ok, files)
            self.assertEqual(said, [goalloop.NO_NEW_LINE])

    def test_a_caller_that_names_no_files_keeps_the_old_refusal(self):
        said = []
        with mock.patch.object(goalloop, "_build_left", return_value=99999):
            self.assertFalse(goalloop.build_may_start(said.append, "build"))
        self.assertEqual(said, [goalloop.NO_NEW_LINE])

    def test_no_loop_clock_means_no_short_build_after_the_drain(self):
        self.assertFalse(self.may(None, DOCS)[0])

    def test_the_figures_are_the_loops_own_time(self):
        ok, floor, left, margin = goalloop.short_after_drain(DOCS, 1240)
        self.assertEqual((ok, floor, left, margin), (True, FLOOR, 1240, MARGIN))


class PassTests(PassHarness):
    """`_pass_steps` after the drain with one queued docs task and 1240 s left: it starts; before, the loop ended with nothing started."""

    def drained_pass(self, files, left=1240):
        said, run = [], mock.Mock(return_value=gr.Outcome(0, "in review", "", "built"))
        quiet = ("_observe", "_slice_summary", "_window_events", "_requeue_stale", "_clear_leftover", "_adopt", "_publish", "_combine", "_ready",
                 "_note_past", "_keep_ready", "_flush")
        values = {
            (goalloop.gs, "take_stale_releases"): [], (goalloop, "_halt"): DRAIN, (goalloop, "lane"): "build", (goalloop, "_conflict"): False,
            (goalloop, "_retry_failed"): False, (goalloop, "_drain_hold"): False, (goalloop, "_may_start"): (True, 0, ()),
            (goalloop.goalbranch, "mode"): "task", (goalloop.goalci, "step"): False, (goalloop, "_held_back"): None,
            (goalloop, "_unpublished"): [], (goalloop, "_task_pending"): [], (goalloop, "_holder_goals"): set(),
            (goalloop, "_guarded_pick"): ("G-0001", "T-01"), (goalloop.gr, "plan_files"): files, (goalloop, "_main_is_behind"): False,
            (goalloop.gr, "next_queued"): "T-01", (goalloop, "goalbudget_ids"): frozenset(), (goalloop, "settle_notes"): [],
            (goalloop, "_after"): None, (goalloop, "budget_stop"): False, (goalloop, "_loop_name"): "", (goalloop.gl, "_shadow_run"): True,
            (goalloop, "_build_left"): left, (goalloop, "_limits_line"): None, (goalloop, "_publish_measure"): None, (goalloop, "_slot_wait"): None,
            (goalloop.goalfix, "note_history"): None,
            (goalloop.goalsync, "take_main"): types.SimpleNamespace(line="main is current.", busy=False, moved=False, current=True)}
        goalloop._DRAIN.set()
        self.addCleanup(goalloop._DRAIN.clear)
        root = __import__("tempfile").mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        ctx = gl.make_ctx(root, out=said.append, now=1_800_000_000)
        with contextlib.ExitStack() as stack:
            for n in quiet:
                stack.enter_context(mock.patch.object(goalloop, n))
            for (owner, name), value in values.items():
                if hasattr(owner, name):
                    stack.enter_context(mock.patch.object(owner, name, return_value=value))
            stack.enter_context(mock.patch.object(goalloop.gl, "_guard"))
            stack.enter_context(mock.patch.object(goalloop.goalpr, "memo_start"))
            stack.enter_context(mock.patch.object(goalloop.goalpr, "memo_end"))
            stack.enter_context(mock.patch.object(goalloop.gl, "_run_one", run))
            stack.enter_context(mock.patch.object(goalloop, "_RUNS", []))
            stack.enter_context(mock.patch.object(goalloop, "_HIST_ROOT", [None]))
            code = goalloop._pass_steps(ctx, "G-0001", goalloop._State())
        return code, said, run

    def test_a_queued_docs_task_starts_after_the_drain_with_1240_s_left(self):
        code, said, run = self.drained_pass(DOCS)
        run.assert_called_once()  # old code: the pass ended at the drain, nothing started
        self.assertIsNone(code)
        line = goalloop.LINE_SHORT_AFTER_DRAIN.format(g="G-0001", t="T-01", floor=FLOOR, left=1240, margin=MARGIN)
        self.assertEqual(said.count(line), 1, said)
        self.assertTrue(line.startswith("Short build after drain: "))

    def test_a_queued_code_task_still_ends_the_loop_at_the_drain(self):
        code, said, run = self.drained_pass(CODE)
        run.assert_not_called()
        self.assertEqual(code, goalloop.OK)
        self.assertFalse([s for s in said if s.startswith("Short build after drain")], said)

    def test_a_docs_task_with_too_little_time_ends_the_loop_at_the_drain(self):
        code, said, run = self.drained_pass(DOCS, left=FLOOR + MARGIN - 1)
        run.assert_not_called()
        self.assertEqual(code, goalloop.OK)

    def test_a_pass_that_started_nothing_gives_up_after_a_few_passes(self):
        st, ctx = goalloop._State(), mock.Mock(root="r")
        with mock.patch.object(goalloop, "lane", return_value="build"), mock.patch.object(goalloop, "_build_left", return_value=1240), \
                mock.patch.object(goalloop, "_guarded_pick", return_value=("G-0001", "T-01")), mock.patch.object(goalloop.gr, "plan_files", return_value=DOCS):
            got = [goalloop._drain_short(ctx, "G-0001", st) for _ in range(goalloop.DRAIN_SHORT_PASSES + 1)]
        self.assertEqual(got, [True] * goalloop.DRAIN_SHORT_PASSES + [False])


if __name__ == "__main__":
    unittest.main()
