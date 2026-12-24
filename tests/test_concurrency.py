"""Concurrency step 1 (owner, 2026-12-11): queue.md has one writer at a time, a budget reservation is checked and
written in one step, and trouble between runs is recorded."""
import os
import time
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

from tests.budget.support import BudgetCase
from umwayi import agents, budget, taskqueue, trouble, units
from umwayi.errors import UmwayiError

REPO = Path(__file__).resolve().parents[1]
WHEN = "2026-12-11"


class QueueWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_adds_from_several_processes_lose_no_row_and_reuse_no_id(self):
        code = ("import sys; from pathlib import Path; from umwayi import taskqueue\n"
                "for i in range(5): taskqueue.add(Path(sys.argv[1]), 'task', f'{sys.argv[2]} {i}', '', '2026-12-11')")
        runs = [subprocess.Popen([sys.executable, "-c", code, str(self.root), name], cwd=REPO,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE) for name in "abcd"]
        for p in runs:
            _, err = p.communicate(timeout=120)
            self.assertEqual(p.returncode, 0, err.decode())
        rows = taskqueue.list_rows(self.root)
        self.assertEqual(len(rows), 20)
        self.assertEqual(len({r.id for r in rows}), 20)

    def test_add_once_from_several_processes_adds_one_row(self):
        code = ("import sys; from pathlib import Path; from umwayi import taskqueue\n"
                "print(taskqueue.add_once(Path(sys.argv[1]), 'task', 'same thing', '', '2026-12-11')[1])")
        runs = [subprocess.Popen([sys.executable, "-c", code, str(self.root)], cwd=REPO, stdout=subprocess.PIPE)
                for _ in range(6)]
        said = sorted(p.communicate(timeout=120)[0].decode().strip() for p in runs)
        self.assertEqual(said, ["False"] * 5 + ["True"])
        self.assertEqual(len(taskqueue.list_rows(self.root)), 1)

    def test_the_lock_can_be_taken_again_by_its_holder(self):
        with taskqueue.locked(self.root):
            row = taskqueue.add(self.root, "task", "inside", "", WHEN)
        self.assertEqual(row.id, "Q-0001")

    def test_a_lock_held_too_long_changes_nothing_and_is_recorded(self):
        (self.root / ".umwayi").mkdir()
        taken, done = threading.Event(), threading.Event()

        def hold():
            with taskqueue.locked(self.root):
                taken.set()
                done.wait(30)

        t = threading.Thread(target=hold)
        t.start()
        self.assertTrue(taken.wait(10))
        try:
            with mock.patch.object(taskqueue, "LOCK_WAIT_SECONDS", 0.1):
                with self.assertRaises(UmwayiError):
                    taskqueue.add(self.root, "task", "late", "", WHEN)
        finally:
            done.set()
            t.join(10)
        self.assertFalse((self.root / "queue.md").exists())
        self.assertIn(" queue_busy", (self.root / trouble.LOG_REL).read_text())


class RealHolderTests(unittest.TestCase):
    """The guide's review point on pull request 357: the wait that runs out, with a second process as the holder, not a
    thread and not a mock of the lock."""

    def test_a_writer_gives_up_after_the_wait_while_another_process_holds_the_queue_lock(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / ".umwayi").mkdir()
            code = ("import sys, time; from pathlib import Path; from umwayi import taskqueue\n"
                    "with taskqueue.locked(Path(sys.argv[1])):\n    print('held', flush=True); time.sleep(30)\n")
            env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]))
            holder = subprocess.Popen([sys.executable, "-c", code, str(root)], stdout=subprocess.PIPE, text=True, env=env)
            try:
                self.assertEqual(holder.stdout.readline().strip(), "held")
                began = time.monotonic()
                with mock.patch.object(taskqueue, "LOCK_WAIT_SECONDS", 1.0):
                    with self.assertRaises(UmwayiError):
                        taskqueue.add(root, "task", "late", "", WHEN)
                waited = time.monotonic() - began
                self.assertGreaterEqual(waited, 0.9)  # it really waited
                self.assertLess(waited, 10)
                self.assertFalse((root / "queue.md").exists())
                self.assertIn(" queue_busy", (root / trouble.LOG_REL).read_text())
            finally:
                holder.kill()
                holder.wait()
                holder.stdout.close()
            row = taskqueue.add(root, "task", "after the holder died", "", WHEN)  # the kernel freed the lock
            self.assertTrue(row.id)


class TroubleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".umwayi").mkdir()

    def test_a_report_writes_one_line_and_one_open_task(self):
        for _ in range(3):
            self.assertTrue(trouble.report(self.root, "budget_race", WHEN))
        lines = (self.root / trouble.LOG_REL).read_text().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertEqual([r.title for r in taskqueue.list_rows(self.root)], ["Concurrency: budget_race"])
        self.assertEqual((self.root / trouble.LOG_REL).stat().st_mode & 0o077, 0)

    def test_an_unknown_word_is_not_written(self):
        self.assertFalse(trouble.report(self.root, "anything else", WHEN))
        self.assertFalse((self.root / trouble.LOG_REL).exists())

    def test_a_root_that_cannot_be_written_does_not_raise(self):
        self.assertFalse(trouble.report(self.root / "missing", "budget_race", WHEN, queue=False))


class ReservationTests(BudgetCase):
    def reserve(self, run, agent="reviewer"):
        """The one-step write of agents.py, called as two runs that both passed the first check would call it."""
        me = types.SimpleNamespace(root=self.root, clock=lambda: WHEN,
                                   agent=types.SimpleNamespace(name=agent, platform="claude-code", provider="", model=""))  # G-0561: the reserve row carries the provider and model
        step = next(v for v in vars(agents).values() if isinstance(v, type) and "_reserve_entry" in vars(v))
        me._budget_log = step._budget_log.__get__(me)
        return step._reserve_entry(me, units.load(self.root, WHEN), run, WHEN, None, "R-1")

    def test_the_second_of_two_runs_cannot_take_room_the_first_took(self):
        self.limits(per_day=150)
        self.assertEqual(self.reserve("a" * 16), (None, None, "a" * 16))
        why, late, _ = self.reserve("b" * 16, "helper")
        self.assertIsNone(why)
        self.assertEqual(late.limit, "per_day")
        self.assertEqual(list(budget.read_ledger(self.root).reserves), ["a" * 16])

    def test_both_are_written_when_both_fit(self):
        self.limits(per_day=200)
        self.assertEqual(self.reserve("a" * 16), (None, None, "a" * 16))
        self.assertEqual(self.reserve("b" * 16, "helper"), (None, None, "b" * 16))
        self.assertEqual(len(budget.read_ledger(self.root).reserves), 2)

    def test_two_runs_that_were_given_one_id_do_not_both_take_it(self):
        """G-0256 C0: the id is chosen inside the one step, so the ledger never holds an id twice (that would stop every
        budget read). The later run takes a fresh id, names the given one and is reported."""
        self.limits(per_day=300)
        self.assertEqual(self.reserve("a" * 16), (None, None, "a" * 16))
        why, late, run = self.reserve("a" * 16)
        self.assertEqual((why, late), (None, None))
        led = budget.read_ledger(self.root)
        self.assertEqual((led.reserves["a" * 16].parent, led.reserves[run].parent), (None, "a" * 16))
        self.assertIn("run_id_taken", (self.root / trouble.LOG_REL).read_text())


if __name__ == "__main__":
    unittest.main()
