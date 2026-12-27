"""Regression test: every gap phrase names its gap through the parser.

The queue module keeps a registry (GAP_PHRASES) of the fixed phrases that
mark a row as a gap row. Other parts of the program produce those rows
(goalrun.py queues "known_limit", "failed" and "fix_cap"; add_lost queues
"lost"). If a phrase is missing from the registry, the row stops reading
as its gap. This test pins the registry and sends every phrase through
gap_title, queue.md parsing, and gap_of, so a missing phrase fails here
instead of passing quietly.
"""

import unittest

from umwayi import taskqueue
from umwayi.errors import UsageError

# The full registry as built. Pinned so that a phrase dropped from the
# registry fails this test instead of being skipped over silently.
EXPECTED_GAP_PHRASES = {
    "known_limit": "ended with a known limit",
    "fix_cap": "hit fix_cap, three fix tries failed",
    "failed": "failed and waits for another try",
    "lost": "was lost when its supervisor ended and waits to be planned again",
    "helper_failed": "had a helper CLI fail, so the seat was shuffled and the task waits for another try",  # G-0391
    "task_fault": "ended in a way the loop did not expect, so the loop went on without it",  # G-0715i
}

# Gap keys produced outside this registry's own module: goalrun.py calls
# queue_gap("known_limit"), queue_gap("failed", cause) and
# queue_gap("fix_cap"), and add_lost queues "lost" for stopped tasks.
PRODUCER_GAPS = ("known_limit", "failed", "fix_cap", "lost", "helper_failed", "task_fault")  # G-0391: goalrun.seat_failed


class GapRegistryTest(unittest.TestCase):
    def test_registry_matches_expected(self):
        self.assertEqual(taskqueue.GAP_PHRASES, EXPECTED_GAP_PHRASES)

    def test_producer_gaps_all_registered(self):
        for gap in PRODUCER_GAPS:
            self.assertIn(gap, taskqueue.GAP_PHRASES)

    def test_each_phrase_matches_its_gap_through_parser(self):
        for gap, phrase in taskqueue.GAP_PHRASES.items():
            with self.subTest(gap=gap):
                title = taskqueue.gap_title("G-0007", "T-02", gap)
                self.assertTrue(title.endswith(phrase))
                row = taskqueue.Row(
                    "Q-0001", "task", title, "open", "none", "", "",
                )
                text = taskqueue.TEMPLATE + taskqueue.format_row(row) + "\n"
                doc = taskqueue.parse(text)
                self.assertEqual(len(doc.rows), 1)
                self.assertEqual(taskqueue.gap_of(doc.rows[0].title), gap)

    def test_phrase_outside_registry_is_no_gap(self):
        title = "Goal G-0007 task T-02 did something else entirely"
        self.assertIsNone(taskqueue.gap_of(title))
        with self.assertRaises(UsageError):
            taskqueue.gap_title("G-0007", "T-02", "something_else")


if __name__ == "__main__":
    unittest.main()
