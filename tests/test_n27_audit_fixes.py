"""N27: the auditor's three blockers on N24 to N26.

FIX 2 (Q-1911): `repeated_refusal` ended a run after 3 refusals in the first 15 s, because the history held no progress yet and the quiet
window was never enforced. Now the run ends only when one call was refused 3 times AND 60 s passed after the last refusal with no progress
(a fingerprint change or new output). The real `_Run.watch` runs on a fake clock and fake logbook rows; `after_stop` and `after_block` run on stubs.
FIX 3a: the slot wait line said "the one pull request slot" whatever the limit. FIX 3b (Q-1905): the gap row wait of N25 had no cap, so a pull
request stuck in review kept every gap row unparked for ever. Real code in planted roots (the Deadlock fixture)."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest import mock

from tests.test_g0641_gap_deadlock import Deadlock
from tests.test_g0666d_gap_deadlock import T0
from tests.test_n26_slot_wait_and_refusal import drive_watch, entry
from umwayi import gapfeed, goal as gl, goalloop as lp, goalrun as gr, taskqueue


def refusals_until(last, n=3, every=10):
    """Rows of the fake logbook: one refusal each `every` s, at most `n`, none after second `last`."""
    return lambda now: [entry() for _ in range(min(int(min(now, last) // every) + 1, n))]


class QuietWindow(unittest.TestCase):
    def test_three_refusals_in_the_first_seconds_do_not_end_a_run_that_finishes_by_itself(self):
        why, t, _run = drive_watch(refusals_until(20), end=50)
        self.assertIsNone(why)  # old code: why is refused_again at the first poll (15 s), the run is cut though it could still finish
        self.assertGreater(t, 50)

    def test_three_refusals_then_sixty_seconds_of_quiet_end_the_run(self):
        why, t, run = drive_watch(refusals_until(20))
        self.assertEqual(why, "refused_again")
        # N-28: the three refusals are seen at second 15 and 30; the time bound ends the run 60 s after the first (second 75), the quiet window would at 90
        self.assertGreaterEqual(t, 15 + gr.REFUSAL_QUIET_S)
        self.assertLessEqual(t, 20 + gr.REFUSAL_QUIET_S + 2 * gr.REFUSAL_POLL_S)
        self.assertEqual(run.refused_again[:2], ("tool_shell (git) by rule none", 3))

    def test_a_refusal_inside_the_window_moves_the_quiet_window_on(self):
        # N-28: the quiet window alone is moved on by the fourth refusal (second 70); the time bound, which the new refusal does not reset, ends it first
        self.assertFalse(gr.refusal_quiet_over(70, [("start", 0)], 100))
        rows = lambda now: [entry() for _ in range(3 + (1 if now >= 70 else 0))]
        why, t, run = drive_watch(rows)
        self.assertEqual(why, "refused_again")
        self.assertLessEqual(t, 15 + gr.REFUSAL_QUIET_S + gr.REFUSAL_POLL_S)
        self.assertEqual(run.refused_again[3][0], "span")

    def test_a_run_that_changes_a_file_keeps_going(self):
        ticks = []
        why, t, _run = drive_watch(refusals_until(20), fp_fn=lambda: (ticks.append(1) or len(ticks), 1))
        self.assertIsNone(why)  # the fingerprint changes at each read: progress
        self.assertGreater(t, 600)

    def test_a_run_that_prints_new_output_is_ended_by_the_time_bound_not_the_quiet_window(self):
        # N-28 (Q-1925): the quiet window alone is reset by output (the audit's defect); the time bound counts no output as progress
        why, t, run = drive_watch(refusals_until(20), lines_at=lambda now: int(now // 20))
        self.assertEqual(why, "refused_again")
        self.assertLess(t, 120)
        self.assertEqual(run.refused_again[3][0], "span")

    def test_progress_before_the_last_refusal_does_not_hold_the_run(self):
        self.assertTrue(gr.refusal_quiet_over(20, [("start", 0), ("progress", 10), ("output", 20)], 80))
        self.assertFalse(gr.refusal_quiet_over(20, [("start", 0), ("progress", 30)], 80))
        self.assertFalse(gr.refusal_quiet_over(20, [("start", 0)], 79))

    def test_other_calls_do_not_count_for_the_call(self):
        rows = lambda now: [entry("git"), entry("ls"), entry("git"), entry("ls")]
        why, _t, _run = drive_watch(rows, end=300)
        self.assertIsNone(why)  # two refusals of each of two calls: no call reached 3


class AfterTheStop(unittest.TestCase):
    def test_the_line_names_the_call_the_count_and_what_was_measured(self):
        said = []
        stub = mock.MagicMock()
        stub.goal, stub.task, stub.say = "G-0001", "T-01", said.append
        stub.refused_again = ("tool_shell (git) by rule none", 3, ("Ask me first", "tool_shell", "git", "none"))
        res = NS(why="refused_again", over=False, unchecked=0, reader=None, code=-15, guard=(), broker_lost=None)
        gr._Run.after_stop(stub, "builder", res)
        self.assertEqual(len(said), 1, said)
        self.assertEqual(said[0], "Goal G-0001 task T-01: the builder run was ended early: the call tool_shell (git) by rule none was refused 3 times, and "
                                  "the quiet window ended it: 60 s passed after the last refusal with no changed file and no new output, so the run is not left to its cap.")

    def stub(self, finished):
        return NS(blocked={"rule": "none", "answer": "Ask me first", "type": "tool_shell", "command": "git"}, goal="G", task="T", worktree="w", root="r",
                  base="b", finish=lambda *a, **k: finished.append(a), unmatched_in_shadow=lambda b: False, say_blocked_call=lambda b: None,
                  swap_on_rule_block=lambda b: None, builder_words=lambda: ("u", "claude"), blocked_and_missing=lambda: False)

    def res(self, code):
        return NS(code=code, why="refused_again", reader=NS(saw_timeout=False, saw_budget=False, tail=["Terminated"], err_tail=[], usage=None))

    def test_the_child_that_the_stop_killed_reads_as_the_refused_call(self):
        for code in (-15, -9, 143, 1, 2):  # a signal, or the code `agent run` gives when its child was stopped
            finished = []
            with mock.patch.object(gr, "block_recommendation", return_value="text"):
                gr._Run.after_block(self.stub(finished), self.res(code))
            self.assertEqual(finished[-1][0], "tool_blocked_by_rule", code)

    def test_a_stopped_child_that_exited_zero_with_no_commit_is_the_refusal_too(self):
        finished = []
        with mock.patch.object(gr, "block_recommendation", return_value="text"), mock.patch.object(gr.GIT, "count_ahead", return_value=0):
            gr._Run.after_block(self.stub(finished), self.res(0))
        self.assertEqual(finished[-1][0], "tool_blocked_by_rule")

    def test_a_stopped_child_that_exited_zero_with_a_commit_keeps_its_work(self):
        finished = []
        with mock.patch.object(gr.GIT, "count_ahead", return_value=1):
            gr._Run.after_block(self.stub(finished), self.res(0))
        self.assertEqual(finished, [])  # the supervisor committed the work: the task goes on to its checks

    def test_block_since_reads_the_same_entries_the_watch_counted(self):
        root = tempfile.mkdtemp(prefix="n27-")
        self.addCleanup(shutil.rmtree, root, True)
        rows = [entry(), entry(), entry()]
        with mock.patch.object(gr.logbook, "read_checked", return_value=rows):
            words = gr.block_since(__import__("pathlib").Path(root), 0)
            again = gr.repeated_refusal(root, 0)
        self.assertEqual((words["type"], words["command"]), ("tool_shell", "git"))
        self.assertEqual(again[1], 3)


class SlotLine(unittest.TestCase):
    def test_with_a_limit_of_one_the_line_says_the_one_slot(self):
        self.assertEqual(lp.slot_wait_why(606, "limit", 1, 1), "pull request #606 holds the one pull request slot")

    def test_with_a_higher_limit_the_line_names_the_count_and_the_limit(self):
        text = lp.slot_wait_why(606, "limit", 4, 4)
        self.assertEqual(text, "4 pull requests are open and the limit is 4 (first #606)")
        self.assertNotIn("the one pull request slot", text)

    def test_a_pull_request_of_the_same_goal_is_named_as_that(self):
        self.assertIn("of the same goal", lp.slot_wait_why(606, "goal", 1, 4))

    def test_the_holder_carries_the_count_and_the_limit_of_goalpr(self):
        ctx = NS(root=tempfile.mkdtemp(prefix="n27-"))
        self.addCleanup(shutil.rmtree, ctx.root, True)
        record = {"id": "T-01", "state": "failed", "branch": "umwayi/G-0001-T-01", "base": "a" * 40, "tip": "b" * 40}
        free = {"kind": "free_restart", "data": {"cause": "already_done", "n": 1}}
        with mock.patch.object(lp.gl, "_events", return_value=([free], None)), mock.patch.object(lp.goalpush, "origin_repo", return_value="o/r"), \
                mock.patch("umwayi.goalgit.run_git", return_value=NS(ok=True)), mock.patch.object(lp.goalpr, "own_number", return_value=None), \
                mock.patch.object(lp.goalpr, "open_split", return_value=([606, 607, 608], [])), \
                mock.patch.object(lp.goalpr, "slot", return_value=(False, 606, "limit")), mock.patch.object(lp.goalpr, "open_limit", return_value=4):
            got = lp._slot_wait_holder(ctx, "G-0001", record)
        self.assertEqual(got, (606, "limit", 3, 4))
        self.assertEqual(lp.LINE_SLOT_WAIT.format(g="G-0001", t="T-01", why=lp.slot_wait_why(*got)).count("3 pull requests are open and the limit is 4"), 1)


class Cap(Deadlock):
    def sweep(self, now, review):
        said = []
        with mock.patch.object(gl, "_in_review", return_value=review, create=True):
            gl.park_stale_rows(gl.make_ctx(self.root, out=said.append, now=now))
        return said

    def passes(self, seconds, review=(("G-0900", "T-01"),), step=70):
        said = []
        for i in range(seconds // step + 1):
            said += self.sweep(T0 + i * step, list(review))
        return said

    def halted_row(self):
        goal = self.new_wait()
        taskqueue.add_row(self.root, "task", gapfeed.title(goal, "T-01", "fix_cap"), "x", self.when, True)

    def test_a_pull_request_in_review_for_less_than_the_cap_parks_no_row(self):
        self.halted_row()
        said = self.passes(gapfeed.WAIT_CAP_S - 200)
        self.assertEqual(gapfeed.open_count(self.root), 1, said)
        self.assertFalse([s for s in said if s.startswith("Gap rows wait no longer")])

    def test_a_pull_request_stuck_past_the_cap_lets_the_passes_count_again_and_parks_the_row(self):
        self.halted_row()
        said = self.passes(gapfeed.WAIT_CAP_S + 12 * 70)  # old code: the row stays open for ever
        self.assertEqual(gapfeed.open_count(self.root), 0, said)
        caps = [s for s in said if s.startswith("Gap rows wait no longer")]
        self.assertEqual(len(caps), 1, said)  # one line for the wait
        self.assertIn("G-0900 T-01 of 1 has been in review for", caps[0])
        self.assertIn("over the cap of 60 minutes", caps[0])

    def test_a_new_pull_request_in_review_starts_the_cap_again(self):
        self.halted_row()
        self.passes(gapfeed.WAIT_CAP_S - 200)
        said = []
        for i in range(10):
            said += self.sweep(T0 + gapfeed.WAIT_CAP_S + i * 70, [("G-0901", "T-02")])
        self.assertEqual(gapfeed.open_count(self.root), 1, said)

    def test_the_wait_over_record_is_cleared_when_no_pull_request_waits(self):
        self.assertEqual(gapfeed.wait_over(self.root, [["G-1", "T-01"]], T0), (False, 0))
        self.assertEqual(gapfeed.wait_over(self.root, [["G-1", "T-01"]], T0 + gapfeed.WAIT_CAP_S), (True, 60))
        gapfeed.wait_clear(self.root)
        self.assertEqual(gapfeed.wait_over(self.root, [["G-1", "T-01"]], T0 + gapfeed.WAIT_CAP_S + 5), (False, 0))


if __name__ == "__main__":
    unittest.main()
