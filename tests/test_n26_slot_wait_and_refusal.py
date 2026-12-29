"""N26 (Q-1909, Q-1911). Fixtures of two faults seen in e2e55.

Q-1909 (G-M0207 T-01): a failed task whose builder already said "satisfied" and whose branch holds the work was run again by a fix try four times
(about 100 UU each) while the own pull request 606 held the one pull request slot. Now the loop makes that try wait: no builder run, one line.
The real `goalloop._retry_failed` and `_slot_wait_holder` run; git and GitHub are doubles.

Q-1911 (G-M0211): a builder was refused the same call again and again and ran 1795 s before the loop saw it. Now the watch of a builder run reads
the refusals of this run and ends the run early when one call was refused REFUSAL_STOP_N times and no progress followed. The real
`repeated_refusal` and `_Run.watch` run on fake logbook entries and a fake child."""
from __future__ import annotations

import shutil
import tempfile
import threading
import unittest
from types import SimpleNamespace as NS
from unittest import mock

from umwayi import goalloop as lp, goalrun as gr

FREE = {"kind": "free_restart", "data": {"cause": "already_done", "n": 1}}


class SlotWait(unittest.TestCase):
    def setUp(self):  # N-27: a real root in a temporary folder, so no run history or lock file lands in the current folder
        self.root = tempfile.mkdtemp(prefix="n26-")
        self.addCleanup(shutil.rmtree, self.root, True)

    def run_loop(self, events, busy, task=None):
        said = []
        ctx = mock.Mock(root=self.root)
        ctx.say = said.append
        st = mock.Mock(held=set(), busy={}, passes=1, idle=False, nostart=set())
        st.note = lambda c, line: said.append(line)
        st.note_once = lambda c, key, line: said.append((key, line))
        record = task or {"id": "T-01", "state": "failed", "branch": "umwayi/G-0001-T-01", "base": "a" * 40, "tip": "b" * 40}
        with mock.patch.object(lp, "_tasks_of_open_goal", return_value=[record]), mock.patch.object(lp, "_holds_pull_request", return_value=None), \
                mock.patch.object(lp, "_rules_refuse", return_value=None), mock.patch.object(lp, "_check_module_missing", return_value=None), \
                mock.patch.object(lp, "build_may_start", return_value=True), mock.patch.object(lp.gs, "task_free", return_value=True), \
                mock.patch.object(lp.gl, "_events", return_value=(events, None)), mock.patch.object(lp.gl, "fix_run") as fix, \
                mock.patch.object(lp.gr, "worktrees_full", return_value=False), mock.patch.object(lp.gl, "close_satisfied", return_value=False), \
                mock.patch.object(lp.goalpush, "origin_repo", return_value="o/r"), mock.patch.object(lp.goalpr, "own_number", return_value=None), \
                mock.patch.object(lp.goalpr, "open_split", return_value=(busy, [])), \
                mock.patch("umwayi.goalgit.run_git", return_value=NS(ok=True)):
            got = lp._retry_failed(ctx, "G-0001", st)
            again = lp._retry_failed(ctx, "G-0001", st)  # the next pass
        return got, again, said, fix, st

    def test_a_busy_slot_and_a_kept_satisfied_branch_start_no_builder_and_say_one_line(self):
        got, again, said, fix, st = self.run_loop([FREE], [606])
        fix.assert_not_called()  # old code: the try starts and a builder runs
        lines = [s for s in said if isinstance(s, tuple) and s[0][0] == "slot_wait"]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0][0], lines[1][0], "the key is the same, so the loop says it once per slice")
        self.assertIn("pull request #606 holds the one pull request slot", lines[0][1])
        self.assertIn("a slot is free", lines[0][1])  # N-27: the line ends with the plain wait
        self.assertIn(("G-0001", "T-01"), st.nostart)

    def test_a_free_slot_starts_the_try(self):
        _got, _again, said, fix, _st = self.run_loop([FREE], [])
        self.assertEqual(fix.call_count, 1, "the slot is free, so the first pass starts the try (the second is held by its key)")
        self.assertFalse([s for s in said if isinstance(s, tuple) and s[0][0] == "slot_wait"])

    def test_without_an_already_done_answer_the_try_starts_whatever_the_slot(self):
        _got, _again, _said, fix, _st = self.run_loop([], [606])
        self.assertTrue(fix.called, "a first fix try is real work: the busy slot does not hold it")

    def test_a_branch_with_no_work_past_its_base_starts_the_try(self):
        record = {"id": "T-01", "state": "failed", "branch": "umwayi/G-0001-T-01", "base": "a" * 40, "tip": "a" * 40}
        _got, _again, _said, fix, _st = self.run_loop([FREE], [606], task=record)
        self.assertTrue(fix.called)

    def test_a_slot_that_cannot_be_read_starts_the_try(self):
        said = []
        ctx = mock.Mock(root=self.root)
        record = {"id": "T-01", "state": "failed", "branch": "umwayi/G-0001-T-01", "base": "a" * 40, "tip": "b" * 40}
        with mock.patch.object(lp.gl, "_events", return_value=([FREE], None)), mock.patch.object(lp.goalpush, "origin_repo", return_value="o/r"), \
                mock.patch("umwayi.goalgit.run_git", return_value=NS(ok=True)), mock.patch.object(lp.goalpr, "open_split", return_value=None):
            self.assertIsNone(lp._slot_wait_holder(ctx, "G-0001", record))
        self.assertEqual(said, [])


def entry(command="git", rule=None, kind="tool_shell", answer="Ask me first"):
    head = f"Rule {rule} gave" if rule else "No rule gave"
    return NS(source="umwayi check", added=f"{head} {answer}; action type: {kind}; command word: {command}", checked="")


class Refusals(unittest.TestCase):
    def test_three_refusals_of_one_call_are_reported_two_are_not(self):
        two = [entry(), entry(), entry("ls")]
        self.assertIsNone(gr.repeated_refusal("r", 0, entries=two))
        got = gr.repeated_refusal("r", 0, entries=two + [entry()])
        self.assertEqual(got[1], 3)
        self.assertIn("tool_shell (git)", got[0])

    def test_entries_before_the_mark_and_other_sources_do_not_count(self):
        rows = [entry(), entry(), entry(), NS(source="agent", added="x", checked="")]
        self.assertIsNone(gr.repeated_refusal("r", 3, entries=rows))
        self.assertEqual(gr.refusal_calls(rows, 0), {("Ask me first", "tool_shell", "git", "none"): 3})

    def test_a_logbook_that_cannot_be_read_says_none(self):
        with mock.patch.object(gr.logbook, "read_checked", side_effect=OSError("busy")):
            self.assertIsNone(gr.repeated_refusal("r", 0))


class Clock:
    """A fake clock for the watch: `sleep` moves time on and the logbook grows by one refusal each 10 s."""

    def __init__(self):
        self.t = 0.0
        self.stop = threading.Event()
        self.policy = None

    def mono(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def when(self):
        return "2026-12-29"


def drive_watch(rows_at, fp_fn=None, end=600, lines_at=None):
    """N-27: run the real `_Run.watch` of a builder on a fake clock and fake logbook rows; (why, seconds, the history of the watch's events)."""
    clock = Clock()
    run = gr._Run.__new__(gr._Run)
    run.env, run.root, run.goal, run.task = clock, "r", "G-0001", "T-01"
    proc = mock.Mock(pid=1)
    proc.poll = lambda: 0 if clock.t > end else (-15 if run.__dict__.get("stopped") else None)
    run.events = lambda: mock.MagicMock()
    run.goal_stopped = lambda: False
    run.sibling_ended = lambda: False
    run.agy_builder = lambda: False
    run.stop_child = lambda p: run.__dict__.update(stopped=True)
    reader = mock.Mock(done=mock.Mock(wait=lambda t: True))
    reader.queue.get_nowait.side_effect = __import__("queue").Empty
    reader.take_counts = (lambda c: ((0, 0, 0), (0, 0, 0))) if lines_at is None else (lambda c: ((0, 0, 0), (lines_at(clock.t), 0, 0)))
    with mock.patch.object(gr.logbook, "read_checked", side_effect=lambda root: rows_at(clock.t)), \
            mock.patch.object(gr.logbook, "WritableWatch", return_value=mock.Mock(check=lambda *a: False)), \
            mock.patch.object(gr.kill, "stopped", return_value=False), mock.patch.object(gr, "_time_up", return_value=False), \
            mock.patch.object(gr.gw, "judge", return_value=None):
        why = run.watch("builder", proc, reader, fp_fn, mark=0)
    return why, clock.t, run


class Watch(unittest.TestCase):
    def watch(self, rows_at):
        why, t, _run = drive_watch(rows_at)
        return why, t

    def test_the_same_call_refused_again_and_again_ends_the_run_early(self):
        why, t = self.watch(lambda now: [entry() for _ in range(min(int(now // 10), 5))])  # N-27: five refusals in 50 s, then quiet
        self.assertEqual(why, "refused_again")  # old code: why is None and the run goes on to its cap
        self.assertLess(t, 600)

    def test_a_run_with_one_refusal_is_not_cut(self):
        why, _t = self.watch(lambda now: [entry()])
        self.assertIsNone(why)


if __name__ == "__main__":
    unittest.main()
