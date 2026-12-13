"""Scan 6 (Q-0372): a watcher's check of the logbook, once a second while a helper runs, stopped the task when the
logbook lock was busy for one whole wait. A busy lock clears by itself and is passed over a few times; every other
finding stops the helper at once."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from umwayi import logbook
from umwayi.errors import UmwayiError

WHEN = "2026-12-13"


class WatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def answers(self, *errors):
        left = list(errors)

        def check(root, when):
            e = left.pop(0) if left else None
            if e is not None:
                raise e
        return mock.patch.object(logbook, "check_writable", check)

    def test_a_logbook_that_can_be_written_is_true(self):
        self.assertTrue(logbook.WritableWatch().check(self.root, WHEN))

    def test_a_busy_lock_is_passed_over_and_the_count_starts_again_after_a_good_check(self):
        busy = logbook.LogbookBusy("busy")
        w = logbook.WritableWatch(limit=3)
        with self.answers(busy, busy, None, busy, busy, None):
            self.assertEqual([w.check(self.root, WHEN) for _ in range(6)], [False, False, True, False, False, True])

    def test_a_lock_that_stays_busy_stops_the_helper_at_the_limit(self):
        busy = logbook.LogbookBusy("busy")
        w = logbook.WritableWatch(limit=3)
        with self.answers(busy, busy, busy):
            self.assertFalse(w.check(self.root, WHEN))
            self.assertFalse(w.check(self.root, WHEN))
            with self.assertRaises(logbook.LogbookBusy):
                w.check(self.root, WHEN)

    def test_any_other_finding_stops_at_once(self):
        w = logbook.WritableWatch()
        with self.answers(UmwayiError("logbook: LOGBOOK.md was changed by hand")):
            with self.assertRaises(UmwayiError) as cm:
                w.check(self.root, WHEN)
        self.assertNotIsInstance(cm.exception, logbook.LogbookBusy)

    def test_the_lock_timeout_is_the_busy_error_and_still_an_umwayi_error(self):
        self.assertTrue(issubclass(logbook.LogbookBusy, UmwayiError))
        logbook.append(self.root, logbook.Entry(WHEN, "test", "a", "b", "c"))
        import fcntl
        import os
        fd = os.open(self.root / logbook.STATE_DIR / logbook.LOCK_NAME, os.O_RDWR)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        with mock.patch.object(logbook, "LOCK_WAIT_SECONDS", 0.05):
            with self.assertRaises(logbook.LogbookBusy):
                logbook.check_writable(self.root, WHEN)


class UnchangedTests(unittest.TestCase):
    """Q-0372: a logbook whose files did not change since the last full check is not read again for 10 seconds."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        logbook.append(self.root, logbook.Entry(WHEN, "test", "a", "b", "c"))
        self.calls = []
        real = logbook.check_writable

        def counted(root, when):
            self.calls.append(when)
            return real(root, when)
        patch = mock.patch.object(logbook, "check_writable", counted)
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_second_check_of_an_unchanged_logbook_reads_nothing(self):
        w = logbook.WritableWatch()
        self.assertTrue(w.check(self.root, WHEN))
        self.assertTrue(w.check(self.root, WHEN))
        self.assertTrue(w.check(self.root, WHEN))
        self.assertEqual(len(self.calls), 1)

    def test_an_append_is_checked_in_full_at_the_next_check(self):
        w = logbook.WritableWatch()
        w.check(self.root, WHEN)
        logbook.append(self.root, logbook.Entry(WHEN, "test", "d", "e", "f"))
        w.check(self.root, WHEN)
        self.assertEqual(len(self.calls), 2)

    def test_an_edit_by_hand_is_found_at_the_next_check(self):
        w = logbook.WritableWatch()
        w.check(self.root, WHEN)
        path = self.root / logbook.LOGBOOK_NAME
        path.write_text(path.read_text(encoding="utf-8").replace("a", "X", 1), encoding="utf-8")
        with self.assertRaises(UmwayiError) as cm:
            w.check(self.root, WHEN)
        self.assertNotIsInstance(cm.exception, logbook.LogbookBusy)

    def test_a_full_check_runs_again_after_its_time(self):
        w = logbook.WritableWatch()
        w.check(self.root, WHEN)
        w.at -= w.FULL_CHECK_S + 1
        w.check(self.root, WHEN)
        self.assertEqual(len(self.calls), 2)

    def test_a_write_in_hand_or_a_missing_file_is_never_passed_over(self):
        w = logbook.WritableWatch()
        w.check(self.root, WHEN)
        pending = self.root / logbook.STATE_DIR / logbook.PENDING_NAME
        pending.write_text("x", encoding="utf-8")
        self.assertIsNone(w.mark(self.root))
        pending.unlink()
        (self.root / logbook.STATE_DIR / logbook.RECORD_NAME).unlink()
        self.assertIsNone(w.mark(self.root))


if __name__ == "__main__":
    unittest.main()
