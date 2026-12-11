"""The guide's review points on pull requests 355 and 357 (channel rows G-0253 and G-0255), as tests.

G-0253 point 1: two writers on one why file do not tear each other's lines. Point 3: a queue with a failed row and a
real gap row counts each as what it is. G-0255 point 5: the trouble log holds fixed words only and is owner only."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.goal import goalsupport
from umwayi import goalwhy, taskqueue, trouble

REPO = Path(__file__).resolve().parents[2]
WRITER = """
import sys
from pathlib import Path
from umwayi import goalwhy
root, goal, who = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
for n in range(200):
    goalwhy.write(root, goal, "T-01", "2026-12-12", [f"writer {who} line {n:03d} " + who * 60])
"""


class WhyFileTests(goalsupport.GoalCase):
    def test_two_processes_that_write_one_why_file_lose_and_tear_no_line(self):
        """Each `write` is one `os.write` on a file opened for append, which the kernel does as one step for a line of
        this size. So two helpers of one task (a tester and a late line of the builder) cannot interleave inside a line."""
        goal = self.approved(1)
        env = dict(os.environ, PYTHONPATH=str(REPO))
        procs = [subprocess.Popen([sys.executable, "-c", WRITER, str(self.root), goal, who], env=env) for who in "ab"]
        for p in procs:
            self.assertEqual(p.wait(60), 0)
        lines = goalwhy.path(self.root, goal, "T-01").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 400)
        for who in "ab":
            mine = [ln for ln in lines if f"writer {who} line" in ln]
            self.assertEqual(len(mine), 200)
            self.assertTrue(all(ln.endswith(who * 60) and ln.count("writer") == 1 for ln in mine))  # whole, never mixed
        self.assertEqual(goalwhy.path(self.root, goal, "T-01").stat().st_mode & 0o777, 0o600)

    def test_a_queue_with_a_failed_row_and_a_gap_row_keeps_them_apart(self):
        goal = self.approved(1)
        taskqueue.add_gap(self.root, goal, "T-01", "failed", self.when, "check_failed")
        taskqueue.add_gap(self.root, goal, "T-01", "known_limit", self.when)
        taskqueue.add_gap(self.root, goal, "T-01", "lost", self.when)
        titles = [r.title for r in taskqueue.list_rows(self.root) if r.status == "open"]
        self.assertEqual(sorted(titles), sorted(taskqueue.gap_title(goal, "T-01", gap) for gap in ("failed", "known_limit", "lost")))
        self.assertEqual(len(set(titles)), 3)
        taskqueue.add_gap(self.root, goal, "T-01", "known_limit", self.when)  # the same gap adds no second row
        self.assertEqual(len([r for r in taskqueue.list_rows(self.root) if r.status == "open"]), 3)


class TroubleLogTests(unittest.TestCase):
    def test_the_trouble_log_takes_fixed_words_only_and_is_owner_only(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / ".umwayi").mkdir()
            for kind in trouble.KINDS:
                self.assertTrue(trouble.report(root, kind, "2026-12-12", queue=False))
            for planted in ("the helper said: rm -rf", "budget_race; extra", "", "run_id_taken\nsecond line"):
                self.assertFalse(trouble.report(root, planted, "2026-12-12", queue=False))
            log = root / trouble.LOG_REL
            self.assertEqual(log.stat().st_mode & 0o777, 0o600)
            words = [line.split()[-1] for line in log.read_text().splitlines()]
            self.assertEqual(sorted(words), sorted(trouble.KINDS))
            self.assertTrue(all(len(line.split()) == 3 for line in log.read_text().splitlines()))  # date, time, word


if __name__ == "__main__":
    unittest.main()
