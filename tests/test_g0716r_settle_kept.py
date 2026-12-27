"""G-0716r (E42-03, the part after the retry): a settle that met a busy logbook twice is kept and written at the next start, at the figure it was read at."""
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from umwayi import agents, budget, logbook, logwrite, units

RUN = "c" * 16


def make(root, ended=True):
    holder = object.__new__(agents._Run)
    holder.root, holder.clock = root, lambda: "2026-12-27"
    holder.budget = {"run": RUN}
    holder.proc = NS(poll=lambda: 0 if ended else None)
    return holder


class SettleKept(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root = Path(self.t.name)
        logbook.append(self.root, budget.entry("2026-12-27", budget.reserve_text(RUN, "u-builder", "claude-code", 6_000_000), "checked", "Nothing is spent."))
        self.reading = units.Reading(units.DECLARED, 1_000_000, "declared")
        self.args = (budget.settle_text(RUN, "u-builder", "claude-code", 6_000_000, self.reading, None), "checked", budget.SETTLE_NOT_DONE)

    def busy(self, seconds):
        ready = threading.Event()

        def hold():
            with logbook._lock(self.root):
                ready.set()
                time.sleep(seconds)
        th = threading.Thread(target=hold)
        th.start()
        self.addCleanup(th.join)
        ready.wait(5)

    def test_e42_03_a_settle_lost_after_the_retry_is_written_at_the_next_start_at_its_figure(self):
        run = make(self.root)
        with mock.patch.object(logbook, "LOCK_WAIT_SECONDS", 0.1), mock.patch.object(logwrite, "RETRY_WAIT_S", 0.1):
            self.busy(1.5)
            why = run._budget_log(*self.args)
            self.assertIsNotNone(why)
            self.assertTrue(run._settle_kept(*self.args, self.reading))
        self.assertEqual([p["run"] for p in logwrite.pending(self.root)], [RUN])
        self.assertEqual(budget.read_ledger(self.root).settles, {})  # still held in full
        time.sleep(1.6)
        led = run._flush_settles(budget.read_ledger(self.root))
        self.assertEqual(led.settles[RUN].micros, 1_000_000)
        self.assertEqual(led.settles[RUN].tag, "declared")
        self.assertEqual(logwrite.pending(self.root), [])

    def test_e42_03_a_run_whose_end_is_not_proven_keeps_nothing(self):
        run = make(self.root, ended=False)
        run._log_busy = True
        self.assertFalse(run._settle_kept(*self.args, self.reading))
        run = make(self.root)
        run._log_busy = False  # another failure than a busy lock: the entry may have been half written
        self.assertFalse(run._settle_kept(*self.args, self.reading))

    def test_e42_03_a_run_the_ledger_has_settled_already_is_dropped_not_written_twice(self):
        run = make(self.root)
        run._log_busy = True
        self.assertTrue(run._settle_kept(*self.args, self.reading))
        self.assertIsNone(run._budget_log(*self.args))
        before = len(logbook.read_checked(self.root))
        run._flush_settles(budget.read_ledger(self.root))
        self.assertEqual(len(logbook.read_checked(self.root)), before)
        self.assertEqual(logwrite.pending(self.root), [])


if __name__ == "__main__":
    unittest.main()
