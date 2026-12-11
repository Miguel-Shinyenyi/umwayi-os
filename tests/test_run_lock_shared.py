"""G-0256 L-01: the run lock as readers and writers. A helper that a goal supervisor started takes it shared and its own
worktree's lock exclusive; every other run still takes it exclusive."""
import tempfile
import unittest
from pathlib import Path

from tests.budget.support import READ, BudgetCase
from umwayi import agents, budget, runlock

RUN_A = "a" * 16


@unittest.skipIf(runlock.fcntl is None, "fcntl is not available on this platform")
class LockTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_readers_go_together_and_a_writer_goes_alone(self):
        with runlock.held(self.root, shared=True):
            with runlock.held(self.root, shared=True):
                with self.assertRaises(runlock.RunLockBusy):
                    with runlock.held(self.root):
                        pass
        with runlock.held(self.root):
            with self.assertRaises(runlock.RunLockBusy):
                with runlock.held(self.root, shared=True):
                    pass
        with runlock.held(self.root):  # all let go
            pass

    def test_a_worktree_has_one_lock_whatever_its_spelling(self):
        work = self.root / "work"
        work.mkdir()
        name = runlock.work_lock_name(work)
        self.assertRegex(name, r"^work-[0-9a-f]{16}\.lock$")
        self.assertEqual(name, runlock.work_lock_name(str(work) + "/"))
        self.assertEqual(name, runlock.work_lock_name(work / ".." / "work"))
        self.assertNotEqual(name, runlock.work_lock_name(self.root / "other"))
        with runlock.held(self.root, name):
            with self.assertRaises(runlock.RunLockBusy):
                with runlock.held(self.root, name):
                    pass


@unittest.skipIf(runlock.fcntl is None, "fcntl is not available on this platform")
class HelperTests(BudgetCase):
    def supervised(self, name="reviewer"):
        return self.umwayi("run", name, "--prompt", "Do the task", "--run-id", RUN_A, extra=self.script(READ))

    def started(self):
        return len(budget.read_ledger(self.root).reserves)

    def workdir(self, name="reviewer"):
        return agents.find(agents.load(self.root), name).workdir

    def test_a_goal_helper_starts_beside_another_goal_helper(self):
        with runlock.held(self.root, shared=True):  # the helper of another goal run
            p = self.supervised()
        self.assertEqual((p.returncode, self.started()), (0, 1), p.stdout + p.stderr)

    def test_a_goal_helper_does_not_start_beside_an_exclusive_run(self):
        with runlock.held(self.root):  # a job, a workflow or a chat
            p = self.supervised()
        self.assertEqual((p.returncode, self.started()), (3, 0))
        self.assertIn("did not start: another umwayi run holds the run lock", self.log_text())

    def test_a_plain_agent_run_does_not_start_beside_a_goal_helper(self):
        with runlock.held(self.root, shared=True):
            p = self.run_agent("reviewer", READ)
        self.assertEqual((p.returncode, self.started()), (3, 0))

    def test_two_helpers_never_work_in_one_worktree(self):
        with runlock.held(self.root, runlock.work_lock_name(self.workdir())):
            p = self.supervised()
        self.assertEqual((p.returncode, self.started()), (3, 0))
        p = self.supervised()  # the lock is free again
        self.assertEqual((p.returncode, self.started()), (0, 1))

    def test_a_goal_helper_lets_both_locks_go_when_it_ends(self):
        self.supervised()
        with runlock.held(self.root):
            with runlock.held(self.root, runlock.work_lock_name(self.workdir())):
                pass


if __name__ == "__main__":
    unittest.main()
