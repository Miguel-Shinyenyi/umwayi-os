"""G-0724e (Q-1806 E49-02, Q-1824 E49-18): the interval snapshot, the save before the end steps, the restore line, the session store skip line."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import container, sessionstore, snapshot
from tests.test_deploy_container import Case


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class IntervalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home, self.store = Path(self.tmp.name) / "home", Path(self.tmp.name) / "vol"
        self.home.mkdir()

    def test_default_is_ten_minutes_and_the_word_changes_it(self):
        self.assertEqual(container.snapshot_every_s({}), 600.0)
        self.assertEqual(container.snapshot_every_s({"UMWAYI_SNAPSHOT_EVERY_MIN": "5"}), 300.0)
        self.assertEqual(container.snapshot_every_s({"UMWAYI_SNAPSHOT_EVERY_MIN": "x"}), 600.0)
        self.assertEqual(container.snapshot_every_s({"UMWAYI_SNAPSHOT_EVERY_MIN": "0"}), 600.0)

    def test_the_interval_save_happens_with_a_fake_clock(self):
        clock = Clock()
        live = container.SliceSnapshots(self.home, self.store, 600.0, clock)
        clock.t = 599
        self.assertFalse(live.due())
        clock.t = 600
        self.assertTrue(live.due())
        self.assertEqual(live.save(), 1)
        self.assertFalse(live.due())  # the clock of the interval starts again at the save
        clock.t = 1200
        self.assertTrue(live.due())

    def test_a_preemption_loses_at_most_the_interval(self):
        clock = Clock()
        live = container.SliceSnapshots(self.home, self.store, 600.0, clock)
        saved_at = 0.0
        for minute in range(1, 31):  # 30 minutes of work, one minute at a time
            clock.t = minute * 60.0
            if live.due() and live.save() is not None:
                saved_at = clock.t
        lost = clock.t - saved_at  # the container dies here
        self.assertLessEqual(lost, 600.0)
        self.assertEqual(len(snapshot.numbers(self.store)), 3)  # at 10, 20 and 30 minutes

    def test_before_end_saves_unless_one_was_just_written(self):
        clock = Clock()
        live = container.SliceSnapshots(self.home, self.store, 600.0, clock)
        clock.t = 30
        self.assertIsNone(live.before_end())  # saved 30 s ago (here: at the start): inside the minimum gap
        clock.t = 400
        self.assertEqual(live.before_end(), 1)


class EndStepsTests(Case):
    def run_with_events(self, exit_code):
        events = []
        clock = Clock()
        real_save = snapshot.save
        real_store = container.sessionstore.save_changed

        def in_driver():
            clock.t = 900.0  # the slice ran 15 minutes without an interval save (the keep thread is not run)

        def save(home, store, *a, **k):
            events.append("snapshot")
            return real_save(home, store, *a, **k)

        def store_save(*a, **k):
            events.append("store-final" if k.get("force") else "store")
            return real_store(*a, **k)

        self.in_driver = in_driver
        self.driver_exit = exit_code
        with mock.patch.object(container, "_mono", clock), mock.patch.object(container.snapshot, "save", save), \
                mock.patch.object(container.sessionstore, "save_changed", store_save), mock.patch.object(container, "FLAG_EVERY_S", 3600):
            r = self.slice()
        return events, r

    def test_the_snapshot_is_saved_before_the_end_steps_when_the_driver_did_not_end_cleanly(self):
        events, r = self.run_with_events(1)  # N35 (Q-1937): an error exit keeps the save before the end steps
        self.assertEqual(events[:2], ["snapshot", "store-final"], events)  # before the long end steps
        self.assertEqual(events[-1], "snapshot")  # and the slice end save stays
        self.assertEqual(r["saved"], 2)

    def test_a_clean_driver_exit_leaves_the_save_before_the_end_steps_out(self):
        events, r = self.run_with_events(0)  # N35 (Q-1937): the SIGTERM delta covers a kill in the end steps; one full save at the end
        self.assertEqual(events[0], "store-final", events)
        self.assertEqual(events.count("snapshot"), 1, events)
        self.assertEqual(r["saved"], 1)
        self.assertTrue(any(ln == container.LINE_BEFORE_END_SKIPPED % "toy" for ln in self.out), self.out)

    def test_a_restore_says_which_snapshot_and_when_once(self):
        self.slice()  # writes snapshot 1
        import shutil
        shutil.rmtree(self.p.home)
        self.out.clear()
        self.slice(now=9000)
        lines = [x for x in self.out if x.startswith("Snapshot ") and "restored" in x]
        self.assertEqual(len(lines), 1, self.out)
        self.assertRegex(lines[0], r"^Snapshot \d+ restored; the slice before it was saved at \d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\.$")


class StoreLineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home, self.store = Path(self.tmp.name) / "home", Path(self.tmp.name) / "vol"
        for rel in (".factory/sessions", ".grok/sessions"):
            d = self.home / rel
            d.mkdir(parents=True)
            (d / "a.json").write_text(rel * 10)
        self.lines, self.seen = [], {}

    def test_unchanged_units_are_skipped_and_changed_ones_saved(self):
        self.assertEqual(sessionstore.save_changed(self.store, self.home, self.seen, self.lines.append), 2)
        self.assertRegex(self.lines[0], r"^Session store: 2 unit\(s\) changed, 0 unchanged and skipped, \d+ KB\.$")
        self.lines.clear()
        self.assertEqual(sessionstore.save_changed(self.store, self.home, self.seen, self.lines.append), 0)  # nothing changed: nothing copied
        (self.home / ".grok/sessions/a.json").write_text("new bytes here" * 100000)  # over 1 MB, so the pass says its line
        self.assertEqual(sessionstore.save_changed(self.store, self.home, self.seen, self.lines.append, now=lambda: __import__("time").monotonic() + 10000.0), 1)
        self.assertRegex(self.lines[-2], r"^Session store: 1 unit\(s\) changed, 1 unchanged and skipped, \d+ KB\.$")
        self.assertTrue((self.store / "sessions" / "home" / ".grok/sessions/a.json").read_text() == "new bytes here" * 100000)
        self.assertEqual((self.store / "sessions" / "home" / ".factory/sessions/a.json").read_text(), ".factory/sessions" * 10)


if __name__ == "__main__":
    unittest.main()
