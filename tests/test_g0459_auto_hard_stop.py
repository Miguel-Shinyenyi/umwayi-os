"""G-0459 (guide point 4): at most 12 automatic starts a UTC day (answers, replans, rechecks), kept in `.umwayi/auto-count-DAY`,
enforced even while limits_paused. A fake clock, a planted root, fake judges: no network."""
import datetime
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import autocount, driver, panelstep
from tests.test_g0437_panel_answers_needs_you import Base
from tests.test_g0441_recheck_loops import LIST

PAUSED = {"UMWAYI_LIMITS_PAUSED": "1"}
DAY1 = datetime.datetime(2026, 12, 22, 23, 59, tzinfo=datetime.timezone.utc)
DAY2 = datetime.datetime(2026, 12, 23, 0, 1, tzinfo=datetime.timezone.utc)


class Clock:
    now = DAY1


def fake_today(now=None):
    return autocount.datetime.datetime.date(now or Clock.now).isoformat()


class CounterTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))

    def test_count_raises_and_the_line_says_n_of_12(self):
        self.assertEqual(autocount.today_line(self.root, "2026-12-22"), "Automatic answers today: 0 of 12")
        for _ in range(3):
            self.assertTrue(autocount.raise_count(self.root, "2026-12-22"))
        self.assertEqual(autocount.today_line(self.root, "2026-12-22"), "Automatic answers today: 3 of 12")
        self.assertEqual(autocount.read_count(self.root, "2026-12-23"), 0, "a new day starts at 0")

    def test_the_thirteenth_is_held_with_the_reset_said_and_a_bad_file_holds(self):
        out = []
        for _ in range(12):
            self.assertTrue(autocount.allowed(self.root, out.append, "d"))
            autocount.raise_count(self.root, "d")
        self.assertFalse(autocount.allowed(self.root, out.append, "d"))
        self.assertIn("next UTC day", out[-1])
        self.assertIn("waits for the owner", out[-1])
        (Path(self.root) / autocount.MARKER_DIR / "auto-count-e").write_text("x\n")
        self.assertFalse(autocount.allowed(self.root, out.append, "e"))

    def test_the_driver_prints_the_count_line_before_the_boot_line(self):
        lines = []
        d = mock.Mock(root=self.root, environ={}, out=lines.append, today=lambda: "2026-12-22")
        d.p.id = "self"
        driver.Driver.print_boot_today(d)
        self.assertEqual(lines[0], "[self] Automatic answers today: 0 of 12")
        self.assertTrue(lines[1].startswith("[self] Boot today:"))


class HardStopTests(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(autocount, "today", lambda now=None: fake_today(now))
        p.start()
        self.addCleanup(p.stop)
        Clock.now = DAY1

    def fill(self, n, day="2026-12-22"):
        folder = Path(self.root) / autocount.MARKER_DIR
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{autocount.COUNT_PREFIX}{day}").write_text(f"{n}\n", encoding="ascii")

    def wait_again(self, goal):
        self.classes(goal, "no_model", "no_model")

    def run_paused(self, goal):
        given = []
        got = self.vote(goal, builders=LIST, environ=PAUSED, give=lambda root, g, t, word, out: given.append(word) or True)
        return got, given

    def test_the_twelfth_answer_goes_and_the_thirteenth_is_refused_with_limits_paused(self):
        goal = self.cap_goal("no_model", "no_model")
        self.fill(11)
        got, given = self.run_paused(goal)
        self.assertEqual((got, given), ("answered_yes", ["yes"]), self.out)
        self.assertEqual(autocount.read_count(self.root, "2026-12-22"), 12)
        self.wait_again(goal)
        got, given = self.run_paused(goal)
        self.assertNotIn("answered", got)
        self.assertEqual(given, [])
        self.assertTrue(any("hard stop of 12 automatic starts" in l and "next UTC day" in l for l in self.out), self.out)
        self.assertEqual(autocount.read_count(self.root, "2026-12-22"), 12, "a refused step is not counted")

    def test_a_new_day_resets_the_count(self):
        goal = self.cap_goal("no_model", "no_model")
        self.fill(12)
        self.assertEqual(self.run_paused(goal)[1], [])
        Clock.now = DAY2
        self.wait_again(goal)
        got, given = self.run_paused(goal)
        self.assertEqual((got, given), ("answered_yes", ["yes"]), self.out)
        self.assertEqual(autocount.read_count(self.root, "2026-12-23"), 1)

    def test_day_gate_refuses_a_replan_at_the_stop_even_paused_and_counts_one_below_it(self):
        out = []
        self.fill(11)
        self.assertTrue(panelstep._day_gate(self.root, PAUSED, out.append, count_it=True))
        self.assertEqual(autocount.read_count(self.root, "2026-12-22"), 12)
        self.assertFalse(panelstep._day_gate(self.root, PAUSED, out.append, count_it=True))
        self.assertIn("hard stop", out[-1])


if __name__ == "__main__":
    unittest.main()
