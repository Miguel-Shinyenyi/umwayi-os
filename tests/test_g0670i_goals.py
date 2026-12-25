"""G-0670i (e2e31 audit rows B20, F3, B1, X14, F4, B8). Fakes only: planted roots, no network, no subprocess."""
import re
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from deploy import shadow
from tests.test_g0641_gap_deadlock import Deadlock
from tests.test_g0556_gap_waits import fill
from umwayi import gapfeed, panel, taskqueue


class HaltedWait(Deadlock):
    def test_a_full_cap_records_a_wait_for_a_free_row(self):
        fill(self.root, self.when)
        with mock.patch.object(gapfeed, "say", lambda line: None):
            self.assertIsNone(gapfeed.feed_failed(self.root, "G-M0011", "T-01", "scope", False, self.when))
        got = gapfeed.panel_wait(self.root, "G-M0011", "T-01", "failed_scope", {"UMWAYI_NEEDS_YOU": "1"}) or gapfeed.waits(self.root)
        self.assertTrue(got)
        self.assertIn(gapfeed.FULL, [v["word"] for v in gapfeed.waits(self.root).values()])

    def test_the_wait_ends_when_the_row_is_added(self):
        fill(self.root, self.when)
        with mock.patch.object(gapfeed, "say", lambda line: None):
            gapfeed.feed_failed(self.root, "G-M0011", "T-01", "scope", False, self.when)
            taskqueue.close(self.root, taskqueue.open_tasks(self.root)[0].id, self.when, reason="test")
            self.assertIsNotNone(gapfeed.feed_failed(self.root, "G-M0011", "T-01", "scope", False, self.when))
        self.assertEqual(gapfeed.waits(self.root), {})


class SeatWords(unittest.TestCase):
    def test_each_state_has_one_word_of_the_set(self):
        with tempfile.TemporaryDirectory() as d:
            got = shadow.seat_words(Path(d), ["a", "b", "c", "d", "w"], {"w"}, {"a"}, {"b"}, {"c"})
        self.assertEqual(got, {"a": "off", "b": "usage_limit", "c": "exit_2"})
        self.assertTrue(set(got.values()) <= set(shadow.SEAT_WORDS))

    def test_a_not_ready_mark_gives_its_own_word(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch("umwayi.roleseats.not_ready", return_value={"muse": "usage_limit", "x": "other"}):
                got = shadow.seat_words(Path(d), ["muse", "x"], set(), set(), set(), set())
        self.assertEqual(got, {"muse": "usage_limit"})

    def test_the_line_is_printed_once(self):
        buf = io.StringIO()
        with tempfile.TemporaryDirectory() as d, redirect_stdout(buf):
            for _ in range(3):
                shadow._say_not_drawn(Path(d), ["muse"], set(), {"muse"}, set(), set())
        self.assertEqual(re.sub(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ ", "", buf.getvalue()), "Panel seat: muse not drawn: off.\n")  # G-0681d on purpose: the default say puts the time in front


class SilentLabel(unittest.TestCase):
    def test_a_silent_judge_is_not_a_split(self):
        from deploy import panelstep
        from umwayi import queuedecide
        acc = panel.Verdict("accept", ("ok",), "ok")
        self.assertIsNone(queuedecide.meaning(acc, None))
        self.assertIsNone(queuedecide.meaning(None, None))
        self.assertEqual(queuedecide.meaning(acc, panel.Verdict("accept", (), "ok")), "accept")
        self.assertEqual(panelstep._verdict_words(None), "silent")
        self.assertEqual(panelstep._verdict_words(acc), "accept ok")
        self.assertEqual(panelstep._verdict_words(panel.Verdict("reject", ("scope", "x"), "no")), "reject scope,x")


if __name__ == "__main__":
    unittest.main()
