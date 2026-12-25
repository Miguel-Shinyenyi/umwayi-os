"""G-0459 (guide point 4): at most 12 automatic starts a UTC day (answers, replans, rechecks), kept in `.umwayi/auto-count-DAY`,
enforced even while limits_paused. A fake clock, a planted root, fake judges: no network."""
import datetime
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import autocount, driver, judgeslice, panelstep
from tests.test_g0437_panel_answers_needs_you import Base, RoundCase
from tests.test_g0441_recheck_loops import LIST
from umwayi import taskqueue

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
        self.assertEqual(autocount.today_line(self.root, "2026-12-22"),
                         "Automatic answers today: 3 of 12 (answers 0, rechecks 0, replans 0, queue 0, other 3)")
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


class KindTests(unittest.TestCase):
    """G-0492: the file keeps the kind of each count; an old file with a whole number only reads as `other`."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))

    def test_the_line_says_what_the_count_was_made_of_and_the_stop_reads_only_the_total(self):
        for kind in ("answer", "answer", "replan", "queue", "queue", "queue", "recheck", "nonsense"):
            self.assertTrue(autocount.raise_count(self.root, "d", kind))
        self.assertEqual(autocount.read_count(self.root, "d"), 8)
        self.assertEqual(autocount.today_line(self.root, "d"),
                         "Automatic answers today: 8 of 12 (answers 2, rechecks 1, replans 1, queue 3, other 1)")

    def test_an_old_record_with_one_number_reads_as_other_and_new_counts_add_to_it(self):
        folder = Path(self.root) / autocount.MARKER_DIR
        folder.mkdir()
        (folder / "auto-count-d").write_text("5\n", encoding="ascii")
        self.assertEqual(autocount.read_kinds(self.root, "d")["other"], 5)
        autocount.raise_count(self.root, "d", "queue")
        self.assertEqual(autocount.read_count(self.root, "d"), 6)
        self.assertEqual(autocount.read_kinds(self.root, "d"), {"answer": 0, "recheck": 0, "replan": 0, "queue": 1, "other": 5})

    def test_the_count_is_kept_on_disk_so_a_restarted_slice_reads_it_and_a_new_day_starts_at_zero(self):
        autocount.raise_count(self.root, "2026-12-22", "answer")
        self.assertEqual(autocount.read_count(self.root, "2026-12-22"), 1)  # a new reader, as a new slice has
        self.assertEqual(autocount.read_count(self.root, "2026-12-23"), 0)
        self.assertEqual(autocount.today_line(self.root, "2026-12-23"), "Automatic answers today: 0 of 12")


class ReplanCountTests(RoundCase):
    """G-0492: a replan is counted once, and only when it really goes. A refusal at the last round starts nothing and costs nothing."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(autocount, "today", lambda now=None: fake_today(now))
        p.start()
        self.addCleanup(p.stop)
        Clock.now = DAY1
        self.verdicts = {"muse-code": "reject", "opencode": "reject"}

    def test_a_replan_counts_one_replan(self):
        goal = self.row_goal()
        self.assertEqual(self.vote(goal), "replan", self.out)
        self.assertEqual(autocount.read_count(self.root, "2026-12-22"), 1)
        self.assertEqual(autocount.read_kinds(self.root, "2026-12-22")["replan"], 1)

    def test_a_refusal_at_the_last_round_counts_nothing(self):
        goal = self.row_goal()
        with mock.patch.object(panelstep.needsyou, "MAX_PLAN_ROUNDS", 1):
            self.assertNotEqual(self.vote(goal), "replan", self.out)
        self.assertEqual(autocount.read_count(self.root, "2026-12-22"), 0, self.out)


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


class QueueCountTests(RoundCase):
    """G-0469 (guide G-0362 point 2): every queue answer, close and recheck is one automatic start, and the counter file is per UTC day,
    not per slice: 12 queue rows in one slice leave no room for 12 more in a later slice of the same UTC day."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(autocount, "today", lambda now=None: fake_today(now))
        p.start()
        self.addCleanup(p.stop)
        Clock.now = DAY1

    def slice(self):
        return panelstep.queue_decisions(self.root, "claude-build", ["claude-build", "muse-code", "opencode"], run=self.judge, when=self.when,
                                         out=self.out.append, seed="ab" * 8, auto=True, allowed=lambda rid: True, limit=12)

    def test_two_slices_of_twelve_rows_the_same_utc_day_answer_twelve_not_twenty_four(self):
        for n in range(24):
            taskqueue.add(self.root, "decision", f"Rename helper {n}", "Do it.", self.when)
        first = self.slice()
        self.assertEqual(first, ["answered"] * 12, self.out)
        self.assertEqual(autocount.read_count(self.root, "2026-12-22"), 12)
        Clock.now = DAY1.replace(hour=23, minute=59)  # a later slice of the same UTC day
        self.assertEqual(self.slice(), [], self.out)
        self.assertEqual(autocount.read_count(self.root, "2026-12-22"), 12)
        self.assertEqual(len(taskqueue.list_rows(self.root, status="open", kind="decision")), 12)
        self.assertTrue(any("hard stop of 12 automatic starts" in l and "next UTC day" in l for l in self.out), self.out)
        Clock.now = DAY2  # 00:00 UTC: the count starts again
        self.assertEqual(self.slice(), ["answered"] * 12, self.out)
        self.assertEqual(autocount.read_count(self.root, "2026-12-23"), 12)

    def test_a_close_and_a_recheck_count_and_a_recommendation_does_not(self):
        taskqueue.add(self.root, "decision", "Rename the helper file", "Do it.", self.when)
        self.verdicts = {"muse-code": "accept", "opencode": "reject"}  # a split: one recheck
        self.assertEqual(self.slice(), ["recheck"], self.out)
        self.assertEqual(autocount.read_count(self.root, "2026-12-22"), 1)
        self.verdicts = {}
        judgeslice.begin(self.root, "slice-2")  # G-0640 (a): a verdict is kept for its slice only, so the next slice asks the judges again
        self.assertEqual(self.slice(), ["answered"], self.out)
        self.assertEqual(autocount.read_count(self.root, "2026-12-22"), 2)
        taskqueue.add(self.root, "decision", "Rotate the key", "Do it.", self.when)
        judgeslice.begin(self.root, "slice-3")
        self.assertEqual(self.slice(), ["recommended"], self.out)
        self.assertEqual(autocount.read_count(self.root, "2026-12-22"), 2)


if __name__ == "__main__":
    unittest.main()
