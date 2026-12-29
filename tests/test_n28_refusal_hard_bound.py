"""N28 (Q-1925, finishes Q-1911). The early end of a refused builder run had only a quiet window of 60 s after the LAST refusal. Every new
refusal and every new output line reset it, so a builder that retried a refused call every few seconds, or printed text after each refusal,
ran to its cap (e2e55 G-M0211: 1795 s). Now a hard bound ends it: REFUSAL_HARD_N refusals of one call in total, or REFUSAL_SPAN_N refusals within
REFUSAL_SPAN_S with no changed file after the first (output is not progress). The real `_Run.watch` runs on a fake clock and fake logbook rows."""
from __future__ import annotations

import unittest
from types import SimpleNamespace as NS
from unittest import mock

from tests.test_n26_slot_wait_and_refusal import drive_watch, entry
from umwayi import goalrun as gr


def every(seconds, last=10 ** 6):
    """Rows of the fake logbook: one refusal each `seconds` s (the first at `seconds`), none after second `last`."""
    return lambda now: [entry() for _ in range(int(min(now, last) // seconds))]


class Hard(unittest.TestCase):
    def test_refusals_every_five_seconds_with_output_after_each_end_at_the_total_bound(self):
        why, t, run = drive_watch(every(5), lines_at=lambda now: int(now // 5), end=2000)
        self.assertEqual(why, "refused_again")  # old code: why is None, the run goes on to its cap (the child ends at 2000)
        self.assertLess(t, 120)
        self.assertEqual(run.refused_again[3][0], "total")  # ten refusals are seen at the poll of second 60, before the time bound's 60 s grace is over

    def test_ten_refusals_end_the_run_whatever_else_happens(self):
        ticks = []
        why, t, run = drive_watch(every(45), fp_fn=lambda: (ticks.append(1) or len(ticks), 1), lines_at=lambda now: int(now // 3), end=2000)
        self.assertEqual(why, "refused_again")  # a changed file at each read and new output all the time: only the total bound can end it
        self.assertEqual(run.refused_again[3][0], "total")
        self.assertGreaterEqual(run.refused_again[1], gr.REFUSAL_HARD_N)

    def test_a_changed_file_between_refusals_is_progress_for_the_time_bound(self):
        ticks = []
        why, t, _run = drive_watch(every(20, last=100), fp_fn=lambda: (ticks.append(1) or len(ticks), 1), end=400)
        self.assertIsNone(why)  # five refusals, a file changes every 30 s: no bound reached
        self.assertGreater(t, 400)

    def test_the_quiet_window_still_ends_a_silent_run(self):
        why, t, run = drive_watch(lambda now: [entry() for _ in range((now >= 10) + (now >= 400) + (now >= 700))], end=2000)  # 690 s apart: no time bound
        self.assertEqual(why, "refused_again")
        self.assertIsNone(run.refused_again[3])  # the quiet window ended it, no hard bound
        self.assertGreaterEqual(t, 700 + gr.REFUSAL_QUIET_S)
        self.assertLess(t, 700 + 60 + 2 * gr.REFUSAL_POLL_S)

    def test_two_refusals_never_end_a_run(self):
        why, _t, _run = drive_watch(every(5, last=10), end=300)
        self.assertIsNone(why)


class Pure(unittest.TestCase):
    def test_total(self):
        self.assertEqual(gr.refusal_hard_bound(list(range(10)), [("start", 0)], 10), ("total", 10))

    def test_span_needs_three_inside_ten_minutes_and_sixty_seconds_since_the_first(self):
        h = [("start", 0), ("output", 5), ("output", 50)]
        self.assertEqual(gr.refusal_hard_bound([15, 30, 45], h, 75), ("span", 3, 30))
        self.assertIsNone(gr.refusal_hard_bound([15, 30, 45], h, 74))  # the grace of REFUSAL_QUIET_S
        self.assertIsNone(gr.refusal_hard_bound([15, 400, 700], h, 800))  # 685 s apart
        self.assertIsNone(gr.refusal_hard_bound([15, 30], h, 800))

    def test_a_changed_file_after_the_first_refusal_keeps_the_run_output_does_not(self):
        self.assertIsNone(gr.refusal_hard_bound([15, 30, 45], [("start", 0), ("progress", 16)], 200))
        self.assertIsNotNone(gr.refusal_hard_bound([15, 30, 45], [("start", 0), ("progress", 10), ("output", 100)], 200))

    def test_the_text_names_the_bound_and_the_numbers(self):
        self.assertIn("hard bound of 10 refusals", gr.refusal_bound_text(("total", 12)))
        self.assertIn("3 refusals of this call within 30 s (at most 600 s)", gr.refusal_bound_text(("span", 3, 30)))
        self.assertIn("quiet window ended it: 60 s", gr.refusal_bound_text(None))


class AfterTheStop(unittest.TestCase):
    def say(self, bound):
        said = []
        stub = mock.MagicMock()
        stub.goal, stub.task, stub.say = "G-0001", "T-01", said.append
        stub.refused_again = ("tool_shell (git) by rule none", 10, ("Ask me first", "tool_shell", "git", "none"), bound)
        gr._Run.after_stop(stub, "builder", NS(why="refused_again", over=False, unchecked=0, reader=None, code=-15, guard=(), broker_lost=None))
        return said

    def test_the_line_says_which_bound_ended_the_run(self):
        self.assertIn("hard bound of 10 refusals", self.say(("total", 10))[0])
        self.assertIn("time bound was reached", self.say(("span", 3, 30))[0])

    def test_the_hand_off_still_reads_the_refused_call(self):
        finished = []
        stub = NS(blocked={"rule": "none", "answer": "Ask me first", "type": "tool_shell", "command": "git"}, goal="G", task="T", worktree="w", root="r",
                  base="b", finish=lambda *a, **k: finished.append(a), unmatched_in_shadow=lambda b: False, say_blocked_call=lambda b: None,
                  swap_on_rule_block=lambda b: None, builder_words=lambda: ("u", "claude"), blocked_and_missing=lambda: False)
        res = NS(code=-15, why="refused_again", reader=NS(saw_timeout=False, saw_budget=False, tail=["Terminated"], err_tail=[], usage=None))
        with mock.patch.object(gr, "block_recommendation", return_value="text"):
            gr._Run.after_block(stub, res)
        self.assertEqual(finished[-1][0], "tool_blocked_by_rule")


if __name__ == "__main__":
    unittest.main()
