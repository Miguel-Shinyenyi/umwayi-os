"""deploy/proof.py and deploy/first_goal.py (G-0256 T-08, T-04): the owner's later runs, here with stand-ins only."""
import dataclasses
import os
import tempfile
import unittest
from pathlib import Path

from deploy import first_goal, proof
from tests import test_deploy_driver as dt


class RowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / proof.RESULTS

    def test_rows_hold_numbers_yes_no_and_fixed_words_and_nothing_else(self):
        proof.record(self.file, "probe", True, {"kernel": "6.1.0", "note": "see /home/x or `code`", "n": 3.14159, "ok": True})
        proof.record(self.file, "second_run", False)
        got = proof.rows(self.file)
        self.assertEqual([r["name"] for r in got], ["probe", "second_run"])
        self.assertEqual(got[0]["facts"], {"kernel": "6.1.0", "n": 3.1, "note": "not_shown", "ok": True})
        with self.assertRaises(ValueError):
            proof.record(self.file, "Bad Name", True)
        lines = proof.table(self.file)
        self.assertEqual(len(lines), 4)
        self.assertIn("| second_run | NO |", lines[3])
        self.assertEqual(proof.rows(Path(self.tmp.name) / "missing"), [])

    def test_the_probe_row_is_yes_only_when_users_and_disk_locks_work(self):
        good = {"useradd": True, "runuser": True, "flock_disk": True, "flock_volume": False, "volume_keeps_owner": False}
        self.assertTrue(proof.probe_row(self.file, good)["ok"])
        self.assertFalse(proof.probe_row(self.file, dict(good, useradd=False))["ok"])
        self.assertFalse(proof.probe_row(self.file, {})["ok"])
        said = []
        self.assertEqual(proof.main(["probe", str(self.file), str(good)], out=said.append), 0)  # as Python prints a dict
        self.assertEqual(proof.main(["probe", str(self.file), "not json"], out=said.append), 64)
        self.assertEqual(proof.main(["table", str(self.file)], out=said.append), 0)
        self.assertEqual(proof.main(["nope"], out=said.append), 64)

    def test_a_home_that_is_saved_and_restored_is_the_same_file_for_file(self):
        home, store = Path(self.tmp.name) / "home", Path(self.tmp.name) / "vol"
        (home / "root").mkdir(parents=True)
        (home / "root" / "LOGBOOK.md").write_text("entry\n")
        os.symlink("LOGBOOK.md", home / "root" / "link")
        row = proof.snapshot_row(self.file, home, store)
        self.assertEqual((row["ok"], row["facts"]["saved"], row["facts"]["restored"]), (True, 1, 1))
        self.assertFalse(proof.snapshot_row(self.file, home / "missing", store)["ok"])
        self.assertNotEqual(proof.tree_digest(home), proof.tree_digest(store))
        self.assertEqual(proof.main(["conflict", str(self.file), "240", "yes"], out=lambda s: None), 0)
        self.assertEqual(proof.rows(self.file)[-1]["facts"], {"cleared": True, "seconds_to_clear": 240.0})


class TwoProjectsTests(dt.Case):
    def test_two_projects_run_their_slices_at_the_same_time_in_homes_that_are_apart(self):
        file = Path(self.tmp.name) / proof.RESULTS
        other = dataclasses.replace(dt.PROJECT, id="other", volume="umwayi-project-other", repo="https://github.com/someone/other")
        self.modes("exit 0", "exit 0")
        one = self.driver()
        two = self.driver(other)
        two.home = Path(self.tmp.name) / "home-other"
        two.root = two.home / "root"
        row = proof.two_projects(file, [one, two])
        self.assertEqual((row["ok"], row["facts"]["projects"], row["facts"]["homes_apart"]), (True, 2, True), self.out)
        self.assertEqual(len(self.spawned), 2)
        self.assertEqual({a[0][4] for a in self.spawned}, {str(one.root), str(two.root)})
        two.home, two.root = one.home, one.root  # a wrong set up: one home for both
        self.modes("exit 0", "exit 0")
        self.assertFalse(proof.two_projects(file, [one, two])["ok"])


class FirstGoalTests(unittest.TestCase):
    def test_the_caps_add_up_to_at_most_300_and_nothing_starts_without_the_word(self):
        self.assertLessEqual(first_goal.TOTAL_UU, 300)
        self.assertGreaterEqual(first_goal.GOAL_UU, first_goal.TASK_UU)
        said, ran = [], []
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(first_goal.main([d, "--guide", "claude-guide"], out=said.append, run=ran.append), 0)
            self.assertEqual(ran, [])
            self.assertIn("Nothing was started", said[-1])
            self.assertEqual(first_goal.main([d, "--guide", "claude-guide", "--start"], out=said.append,
                                             run=lambda a: ran.append(a) or 0), 0)
            argv = ran[0]
            self.assertEqual(argv[1:6], ["-m", "umwayi", "--root", str(Path(d).resolve()), "goal"])
            self.assertEqual(argv[-4:], ["--guide", "claude-guide", "--plan-budget-uu", "20"])
            for bad in ([], [d], [d, "--guide"], [d, "--guide", "a b"], [d + "/missing", "--guide", "g"], [d, "--model", "x"]):
                self.assertEqual(first_goal.main(bad, out=said.append, run=ran.append), 64, bad)
        self.assertIn("--task-budget-uu 120 --goal-budget-uu 280", first_goal.approve_line("G-0001"))


if __name__ == "__main__":
    unittest.main()
