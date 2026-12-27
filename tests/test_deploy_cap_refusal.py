"""The daily cap refusal says which cause stopped the slice (G-0189 T-01)."""
import dataclasses
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, notify, projects as pj, rootstate
from umwayi import budget, logbook, units

PROJECT = pj.Project("toy", "hackathon", "https://github.com/someone/toy", "umwayi/", "umwayi-project-toy", "queue.md", 50,
                     "0 */6 * * *", True, "MIT")
TOPIC = "t" * 24
PROJECTS_FILE = "/tmp/fake-projects.json"


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        self.out, self.spawned = [], []

    def post(self, url, data, headers):
        return 200

    def driver(self, project=PROJECT, **kw):
        args = dict(out=self.out.append, spawn=self.spawn, clone=self.clone,
                    mono=lambda: 0.0, sleep=lambda s: None, post=self.post,
                    today=lambda: "2026-12-11", environ={notify.TOPIC_ENV: TOPIC})
        args.update(kw)
        d = driver.Driver(project, self.home, 400, **args)
        d.projects_file = PROJECTS_FILE
        return d

    def spawn(self, argv, environ):
        self.spawned.append((argv, environ))
        raise AssertionError("no loop starts on a cap refusal")

    def clone(self, repo, root):
        import os
        os.makedirs(os.path.join(root, ".git"), exist_ok=True)
        return True

    def spend(self, uu):
        root = self.home / "root"
        root.mkdir(parents=True, exist_ok=True)
        run = f"{len(self.out) + uu:016x}"
        logbook.append(root, budget.entry("2026-12-11", budget.reserve_text(run, "a", "claude-code", uu * units.MICROS_PER_UU),
                                          "x", "x"))

    def run_over_cap(self):
        self.spend(60)
        (self.home / "root" / ".git").mkdir(parents=True, exist_ok=True)
        with mock.patch.object(budget, "release_dead_reserves", return_value=None):  # G-0716p (E42-19): a boot settles the open reserve of a dead run; this test is about the cap line of a reserve that still counts
            return self.driver().run()

    def run_unreadable(self):
        (self.home / "root" / ".git").mkdir(parents=True, exist_ok=True)
        with mock.patch.object(rootstate, "spent_today_uu", return_value=None):
            return self.driver().run()


class OverCapTests(Case):
    def test_over_cap_prints_spent_and_cap_figures_on_one_line(self):
        r = self.run_over_cap()
        self.assertEqual((r.exit, r.reason), (3, "daily_cap"))
        lines = [line for line in self.out if "60 UU" in line and "50 UU" in line]
        self.assertEqual(len(lines), 1)

    def test_over_cap_names_projects_file_and_key(self):
        self.run_over_cap()
        lines = [line for line in self.out if "50 UU" in line and "Budget worst case" not in line]  # G-0684b: the worst case line (500 UU, 150 UU) also holds "50 UU"
        self.assertTrue(lines)
        self.assertIn(PROJECTS_FILE, lines[0])
        self.assertIn("daily_cap_uu", lines[0])

    def test_over_cap_says_every_run_in_root_counts(self):
        self.run_over_cap()
        lines = [line for line in self.out if "50 UU" in line and "Budget worst case" not in line]  # G-0684b: the worst case line (500 UU, 150 UU) also holds "50 UU"
        self.assertTrue(lines)
        low = lines[0].lower()
        self.assertIn("every run", low)
        self.assertIn("root", low)
        self.assertIn("counts", low)


class UnreadableLedgerTests(Case):
    def test_unreadable_ledger_says_so_and_not_cap_reached(self):
        r = self.run_unreadable()
        self.assertEqual((r.exit, r.reason), (3, "ledger_unreadable"))  # G-0716w (E43-04): its own end word
        lines = [line for line in self.out if "ledger cannot be read" in line.lower() and line.startswith("Ask me first")]
        self.assertEqual(len(lines), 1)
        for line in self.out:
            self.assertNotIn("cap is reached", line.lower())
        self.assertNotIn("reached", lines[0].lower())


class BothCasesTests(Case):
    def test_both_cases_end_with_exit_3_daily_cap_and_start_no_loop(self):
        r = self.run_over_cap()
        self.assertEqual((r.exit, r.reason, self.spawned), (3, "daily_cap", []))
        self.out.clear()
        self.spawned.clear()
        r = self.run_unreadable()
        self.assertEqual((r.exit, r.reason, self.spawned), (3, "ledger_unreadable", []))  # G-0716w (E43-04)


if __name__ == "__main__":
    unittest.main()
