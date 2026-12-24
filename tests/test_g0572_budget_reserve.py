"""G-0572 (guide review G-0382, point 3): two tasks of one goal that start in the same instant reserve against each
other. One reserve step under the goal budget lock decides and writes the reservation; it ends with the task."""
import threading
import unittest

from tests.test_g0563_parallel_tasks import ParallelCase, A, B
from umwayi import goalrun as gr
from umwayi import goalstate as gs


class ReserveTests(ParallelCase):
    def two(self, extra):
        goal = self.goal_with(A, B)
        self.set_goal_budget(goal, extra)
        return goal

    def test_the_second_start_sees_the_first_reservation(self):
        goal = self.two(40)
        with gs.task_lock(self.root, goal, "T-01"):
            self.assertIsNone(gr.reserve_start(self.root, goal, "T-01"))
            self.assertTrue((self.root / gs.reserve_rel(goal, "T-01")).exists())
            self.assertEqual(gr.reserve_start(self.root, goal, "T-02"), "goal")  # 30 held by T-01, 10 left
            self.assertFalse((self.root / gs.reserve_rel(goal, "T-02")).exists())

    def test_both_start_when_the_goal_budget_fits_both(self):
        goal = self.two(100)
        with gs.task_lock(self.root, goal, "T-01"):
            self.assertIsNone(gr.reserve_start(self.root, goal, "T-01"))
            self.assertIsNone(gr.reserve_start(self.root, goal, "T-02"))

    def test_the_reservation_ends_with_the_task(self):
        goal = self.two(40)
        with gs.task_lock(self.root, goal, "T-01"):
            gr.reserve_start(self.root, goal, "T-01")
            gs.clear_reserve(self.root, goal, "T-01")
            self.assertIsNone(gr.reserve_start(self.root, goal, "T-02"))

    def test_a_reservation_of_a_dead_supervisor_does_not_count(self):
        goal = self.two(40)
        gs.write_reserve(self.root, goal, "T-01", 30)  # no task lock is held: stale
        self.assertIsNone(gr.reserve_start(self.root, goal, "T-02"))

    def test_two_starts_in_the_same_instant_one_wins(self):
        goal = self.two(40)
        barrier, got = threading.Barrier(2), {}

        def start(task):
            with gs.task_lock(self.root, goal, task):
                barrier.wait(5)
                got[task] = gr.reserve_start(self.root, goal, task)
                barrier.wait(5)  # both hold their task locks until both have decided

        threads = [threading.Thread(target=start, args=(t,)) for t in ("T-01", "T-02")]
        for t in threads:
            t.start()
        for t in threads:
            t.join(20)
        self.assertEqual(sorted(got.values(), key=str), [None, "goal"])


if __name__ == "__main__":
    unittest.main()
