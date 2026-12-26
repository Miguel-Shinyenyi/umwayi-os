"""G-0711c T3 (e2e38 E38-17, E38-35, E38-36): the logbook lock names its holder, a check of a verified logbook does not queue behind a full
parse, a stale note costs one full check, and the goal lock wait follows the logbook wait."""
from __future__ import annotations

import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from umwayi import goalrun, logbook
from umwayi.errors import UmwayiError

DAY = "2026-12-26"


def entry(n: int = 0) -> logbook.Entry:
    return logbook.Entry(DAY, "umwayi check", f"entry {n} " + "x" * 100, "none " * 9 + "none", "none")


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0711t3-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        logbook.append(self.root, logbook.Entry(DAY, "t", "a", "b", "c"))
        logbook.seal(self.root, DAY, "t", start_chain=True)
        logbook.append(self.root, entry(1))  # a chained write: the verified note exists
        del getattr(logbook, "HOLD_LINES", [])[:]


class HoldIsNamedInTheRunLog(Case):
    def test_a_slow_hold_leaves_a_line_with_pid_command_step_and_seconds(self):
        with mock.patch.object(logbook, "LOCK_HOLD_NOTE_SECONDS", -1.0), mock.patch.object(sys, "argv", ["/usr/bin/umwayi", "goal", "run"]), \
                mock.patch("sys.stderr", io.StringIO()):
            logbook.append(self.root, entry(2))
        lines = logbook.take_hold_lines()
        self.assertEqual(len(lines), 1, lines)
        self.assertRegex(lines[0], r"^Logbook: the lock was held \d+\.\d s by append \(PID \d+, command umwayi goal\)\.$")
        self.assertEqual(logbook.take_hold_lines(), [])

    def test_a_waiter_is_told_the_command_of_the_holder(self):
        import fcntl
        import os
        with mock.patch.object(sys, "argv", ["umwayi", "agent", "run"]), logbook._lock(self.root, "check_writable"):
            fd = os.open(self.root / ".umwayi" / logbook.LOCK_NAME, os.O_RDWR)
            try:
                with self.assertRaises(OSError):
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                who = logbook._holder(fd)
            finally:
                os.close(fd)
        self.assertRegex(who, rf"^PID {__import__('os').getpid()}, step check_writable, command umwayi agent$")

    def test_a_quick_hold_leaves_no_line(self):
        logbook.append(self.root, entry(3))
        self.assertEqual(logbook.take_hold_lines(), [])


class CheckDoesNotQueueBehindTheExclusiveLock(Case):
    def test_a_check_of_a_verified_logbook_takes_no_exclusive_lock(self):
        with mock.patch.object(logbook, "_lock", side_effect=AssertionError("exclusive lock taken")):
            logbook.check_writable(self.root, DAY)

    def test_a_stale_note_costs_one_full_check_and_the_next_check_is_shared(self):
        note = logbook.verified_path(self.root)
        note.write_text("not a note\n")
        logbook.check_writable(self.root, DAY)  # the full check under the exclusive lock rewrites the note
        self.assertTrue(note.read_text().split()[0].isdigit())
        with mock.patch.object(logbook, "_lock", side_effect=AssertionError("exclusive lock taken")):
            logbook.check_writable(self.root, DAY)

    def test_an_interrupted_write_still_goes_the_exclusive_way(self):
        intent = self.root / ".umwayi" / "logbook.pending"
        intent.write_text("garbage\n")
        with mock.patch.object(logbook, "_lock", side_effect=AssertionError("exclusive lock taken")):
            with self.assertRaises(AssertionError):
                logbook.check_writable(self.root, DAY)

    def test_a_backwards_date_is_still_refused(self):
        with self.assertRaises(UmwayiError) as cm:
            logbook.check_writable(self.root, "2026-12-25")
        self.assertIn("Dates never go backwards", str(cm.exception))

    def test_an_edited_logbook_is_still_refused(self):
        path = self.root / logbook.LOGBOOK_NAME
        path.write_bytes(path.read_bytes() + b"\nhand edit\n")
        with self.assertRaises(UmwayiError):
            logbook.check_writable(self.root, DAY)


class GoalLockWaitFollowsTheLogbookWait(unittest.TestCase):
    def test_the_goal_lock_waits_as_long_as_the_logbook_does(self):
        from umwayi import goalstate
        self.assertGreaterEqual(goalrun.LOCK_TRIES * goalrun.LOCK_WAIT_S, goalstate.BUSY_TRIES * logbook.LOCK_WAIT_SECONDS - 0.01)


if __name__ == "__main__":
    unittest.main()
