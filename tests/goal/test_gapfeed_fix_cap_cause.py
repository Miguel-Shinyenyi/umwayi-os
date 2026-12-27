"""M0144: a fix_cap gap row body names the cause word of the last failed fix try."""

import unittest
from unittest import mock

from umwayi import gapfeed, goalstate as gs, taskqueue

G, T = "G-0001", "T-01"


def fix_try(n, cause=None):
    data = {"try_n": n, "result": "failed"}
    if cause:
        data["cause"] = cause
    return {"kind": "fix_try", "data": data}


class FixCapCauseTests(unittest.TestCase):
    def body(self, events, word="fix_cap"):
        task = {"state": "failed", "reason": "fix_cap"}
        with mock.patch.object(gapfeed, "task_events", return_value=events), \
                mock.patch.object(gs, "read_task", return_value=task), \
                mock.patch.object(gs, "view", side_effect=KeyError(G)):
            return gapfeed.stuck_detail("/nowhere", G, T, word)

    def test_a_failed_try_cause_is_named(self):
        out = self.body([fix_try(1, "fix_scope")])
        self.assertIn("Last failed fix try cause: fix_scope.", out)

    def test_the_last_try_wins(self):
        out = self.body([fix_try(1, "fix_scope"), fix_try(2, "tool_blocked_by_rule")])
        self.assertIn("Last failed fix try cause: tool_blocked_by_rule.", out)
        self.assertNotIn("cause: fix_scope", out)

    def test_no_recorded_cause_gives_no_cause_line_and_no_error(self):
        for events in ([], [fix_try(1)]):
            out = self.body(events)
            self.assertNotIn("Last failed fix try cause", out)
            self.assertTrue(out.startswith("Stuck task %s %s" % (G, T)))
            self.assertNotEqual(out, gapfeed.DETAIL)

    def test_other_words_get_no_cause_line(self):
        self.assertNotIn("Last failed fix try cause", self.body([fix_try(1, "fix_scope")], word="failed_scope"))

    def test_title_unchanged_and_body_within_limits(self):
        self.assertEqual(gapfeed.title(G, T, "fix_cap"), "%s %s parked as fix_cap: %s" % (G, T, gapfeed.FIX["fix_cap"]))
        out = self.body([fix_try(1, "fix_scope"), fix_try(2, "fix_scope"), fix_try(3, "fix_scope")])
        self.assertLessEqual(len(out), taskqueue.MAX_RECOMMENDATION)
        self.assertLessEqual(len(gapfeed.title(G, T, "fix_cap")), taskqueue.MAX_TITLE)


if __name__ == "__main__":
    unittest.main()
