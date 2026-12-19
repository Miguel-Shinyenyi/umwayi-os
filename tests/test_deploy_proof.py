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
        # G-0310 point 6: a symbolic link is not restored (a link could point out of the home), so none is planted here
        row = proof.snapshot_row(self.file, home, store)
        self.assertEqual((row["ok"], row["facts"]["saved"], row["facts"]["restored"]), (True, 1, 1))
        self.assertFalse(proof.snapshot_row(self.file, home / "missing", store)["ok"])
        self.assertNotEqual(proof.tree_digest(home), proof.tree_digest(store))
        self.assertEqual(proof.main(["conflict", str(self.file), "240", "yes"], out=lambda s: None), 0)
        self.assertEqual(proof.rows(self.file)[-1]["facts"], {"cleared": True, "seconds_to_clear": 240.0})


class KillResumeTests(unittest.TestCase):
    """The stand-in loop is a real process that is really killed; the task's states are scripted."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / proof.RESULTS
        self.spawned = []

    def spawn(self, argv):
        import subprocess
        import sys
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
        self.spawned.append((argv, p))
        self.addCleanup(lambda: (p.poll() is None and p.kill(), p.wait()))
        return p

    def run_it(self, states, running="T-01"):
        from unittest import mock
        seq = iter(states)
        last = [states[-1] if states else ("queued", "approved")]
        with mock.patch.object(proof, "_running_task", lambda root, goal: running):
            return proof.kill_resume(self.file, self.tmp.name, "G-0001", spawn=self.spawn, sleep=lambda s: None, wait_s=20,
                                     state=lambda task: next(seq, last[0]))

    def test_a_task_that_is_resumed_and_reaches_review_is_yes_and_the_first_loop_was_really_killed(self):
        row = self.run_it([("running", "start"), ("queued", "resumed"), ("running", "start"), ("in review", "checked")])
        self.assertEqual((row["ok"], row["facts"]["resumed"], row["facts"]["ended_as"]), (True, True, "in_review"))
        self.assertEqual(len(self.spawned), 2)
        self.assertEqual(self.spawned[0][0][-5:], ["goal", "loop", "G-0001", "--wait-seconds", "5"])
        self.assertEqual(self.spawned[0][1].poll(), -9)  # SIGKILL, as a container that ends

    def test_a_task_that_is_stopped_or_never_resumed_is_no(self):
        self.assertFalse(self.run_it([("running", "start"), ("stopped", "supervisor")])["ok"])
        self.assertFalse(self.run_it([("running", "start"), ("queued", "resumed"), ("failed", "builder")])["ok"])
        self.assertEqual(self.run_it([], running=None)["facts"], {"why": "no_task_ran"})


class ConflictWatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / proof.RESULTS

    def watch(self, answers):
        seq = iter(answers)
        return proof.conflict_watch(self.file, self.tmp.name, 7, ask=lambda root, n: next(seq, answers[-1]),
                                    sleep=lambda s: None, every_s=30, watch_s=600)

    def test_the_time_from_conflicting_to_mergeable_is_recorded(self):
        row = self.watch(["OPEN MERGEABLE", "OPEN UNKNOWN", "OPEN CONFLICTING", "OPEN CONFLICTING", "OPEN CONFLICTING", "OPEN MERGEABLE"])
        self.assertEqual((row["ok"], row["facts"]), (True, {"cleared": True, "seconds_to_clear": 90.0}))

    def test_a_pull_request_that_never_conflicts_or_never_clears_is_no(self):
        self.assertEqual(self.watch(["OPEN MERGEABLE"])["facts"]["why"], "never_conflicted")
        self.assertEqual(self.watch(["OPEN CONFLICTING"])["facts"]["why"], "not_cleared")
        self.assertFalse(self.watch(["OPEN CONFLICTING", "CLOSED CONFLICTING"])["ok"])
        self.assertEqual(self.watch([None])["facts"]["why"], "never_conflicted")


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
