"""G-0537: every place the hard stop of automatic starts holds the panel says it, once per slice per reason, with ids only. Real
autocount files in a fake root; the queue and plan sites run the real panelstep code with fake judges."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import autocount, driver, panelstep
from tests.test_g0437_panel_answers_needs_you import RoundCase
from tests.test_g0459_auto_hard_stop import Clock, DAY1, fake_today
from umwayi import taskqueue

PAUSED = {"UMWAYI_LIMITS_PAUSED": "1"}


def held(lines):
    return [x for x in lines if "hard stop of 12" in x]


class Fresh(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        autocount.reset_said()
        self.addCleanup(autocount.reset_said)

    def fill(self, n, day="d"):
        folder = Path(self.root) / autocount.MARKER_DIR
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{autocount.COUNT_PREFIX}{day}").write_text(f"{n}\n", encoding="ascii")


class SayHeld(Fresh):
    def test_once_per_reason_with_ids_only_and_a_reset_for_the_next_slice(self):
        out = []
        self.fill(12)
        for _ in range(3):
            self.assertFalse(autocount.allowed(self.root, out.append, "d", reason="queue", ids=["Q-M0111", "Q-M0112", "bad id; rm -rf"]))
        self.assertEqual(len(held(out)), 1, out)
        self.assertTrue(out[0].endswith(" Stopped step: queue. Waiting: Q-M0111, Q-M0112."), out)
        self.assertIn("(12 today)", out[0])
        self.assertFalse(autocount.allowed(self.root, out.append, "d", reason="answers", ids=["G-0001", "T-01"]))
        self.assertEqual(len(held(out)), 2, out)
        autocount.reset_said()
        self.assertFalse(autocount.allowed(self.root, out.append, "d", reason="queue", ids=["Q-M0113"]))
        self.assertEqual(len(held(out)), 3, out)

    def test_a_quiet_out_prints_to_held_out_and_a_counter_that_cannot_be_read_says_a_question_mark(self):
        quiet, loud = [], []
        self.fill("x")
        self.assertFalse(autocount.allowed(self.root, quiet.append, "d", reason="plans", ids=["G-0002"], held_out=loud.append))
        self.assertEqual((quiet, len(held(loud))), ([], 1))
        self.assertIn("(? today)", loud[0])

    def test_without_a_reason_the_old_line_prints_every_time(self):
        out = []
        self.fill(12)
        autocount.allowed(self.root, out.append, "d")
        autocount.allowed(self.root, out.append, "d")
        self.assertEqual(out, [autocount.LINE_HELD.format(n=12, t=12)] * 2)

    def test_the_count_that_makes_the_stop_says_so_once(self):
        out = []
        self.fill(10)
        for ref in ("row Q-M0111", "row Q-M0112", "row Q-M0113"):
            autocount.count_one(self.root, "d", kind="queue", ref=ref, out=out.append)
        self.assertEqual(autocount.read_count(self.root, "d"), 13)  # the file is not capped here: allowed() holds the stop
        reached = held(out)
        self.assertEqual(len(reached), 1, out)
        self.assertTrue(reached[0].endswith("Stopped step: reached. Waiting: Q-M0112."), reached)

    def test_the_driver_starts_each_slice_with_a_reset(self):
        autocount.say_held(self.root, lambda s: None, "queue", ["Q-1"])
        d = mock.Mock(root=self.root, environ={}, out=lambda s: None, today=lambda: "2026-12-22")
        d.p.id = "self"
        driver.Driver.print_boot_today(d)
        out = []
        self.assertTrue(autocount.say_held(self.root, out.append, "queue", ["Q-1"]))
        self.assertEqual(len(out), 1)


class Sites(Fresh):
    def test_the_day_gate_says_it_once_for_answers_and_to_held_out_for_a_replan(self):
        self.fill(12, autocount.today())
        out, quiet = [], []
        self.assertFalse(panelstep._day_gate(self.root, PAUSED, out.append, ids=["G-0001", "T-01"]))
        self.assertFalse(panelstep._day_gate(self.root, PAUSED, out.append, ids=["G-0001", "T-01"]))
        self.assertEqual(len(held(out)), 1, out)
        self.assertTrue(out[0].endswith("Stopped step: answers. Waiting: G-0001, T-01."), out)
        self.assertFalse(panelstep._day_gate(self.root, PAUSED, quiet.append, reason="plans", ids=["G-0009"], held_out=out.append))
        self.assertEqual(quiet, [])
        self.assertTrue(held(out)[-1].endswith("Stopped step: plans. Waiting: G-0009."), out)

    def test_the_recheck_site_says_it(self):
        self.fill(12, autocount.today())
        out = []
        with mock.patch.object(panelstep.needsyou, "split_word", lambda a, b: "split"):
            got = panelstep._split_rechecks(self.root, "G-0007", "T-02", "b", [], "roles", "f", "s", 1, "owner", out.append,
                                            lambda *a: None, {}, True)
        self.assertEqual(got[-1], "owner")
        self.assertEqual(len(held(out)), 1, out)
        self.assertTrue(out[0].endswith("Stopped step: rechecks. Waiting: G-0007, T-02."), out)


class QueueSite(RoundCase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(autocount, "today", lambda now=None: fake_today(now))
        p.start()
        self.addCleanup(p.stop)
        Clock.now = DAY1
        autocount.reset_said()
        self.addCleanup(autocount.reset_said)

    def slice(self):
        return panelstep.queue_decisions(self.root, "claude-build", ["claude-build", "muse-code", "opencode"], run=self.judge, when=self.when,
                                         out=self.out.append, seed="ab" * 8, auto=True, allowed=lambda rid: True, limit=12)

    def test_the_queue_phase_says_the_stop_once_with_the_waiting_row_ids(self):
        folder = self.root / autocount.MARKER_DIR
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{autocount.COUNT_PREFIX}2026-12-22").write_text("12\n", encoding="ascii")
        rows = [taskqueue.add(self.root, "decision", f"Rename helper {n}", "Do it.", self.when) for n in range(3)]
        self.assertEqual(self.slice(), [], self.out)
        self.assertEqual(self.slice(), [], self.out)
        got = held(self.out)
        self.assertEqual(len(got), 1, self.out)
        self.assertIn("Stopped step: queue. Waiting: Q-", got[0])
        self.assertEqual(got[0].count("Q-"), 3, got)


if __name__ == "__main__":
    unittest.main()
