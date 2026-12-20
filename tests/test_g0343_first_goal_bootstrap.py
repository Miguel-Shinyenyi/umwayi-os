"""G-0343: the root excludes its own `.umwayi/` (Q-0939) and the driver starts the first planning goal (Q-0940).

Fakes only: no helper runs, no credit is spent, no goal command starts."""
import subprocess
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from deploy import boot, driver, first_goal
from tests import test_deploy_driver as base

TODAY = "2026-12-19"


class ExcludeTests(base.Case):
    def setUp(self):
        super().setUp()
        self.origin = Path(self.tmp.name) / "origin"
        self.origin.mkdir()
        self.git(self.origin, "init", "--quiet", "-b", "main")
        self.commit(self.origin, "a.txt")
        self.home.mkdir()
        self.root = self.home / "root"
        subprocess.run(["git", "clone", "--quiet", str(self.origin), str(self.root)], check=True, env=base.GIT_ENV)
        self.commit(self.origin, "b.txt")
        self.d = self.driver(git=lambda root, *a: subprocess.run(["git", "-C", root, *a], capture_output=True, text=True,
                                                                  env=base.GIT_ENV, timeout=60, check=False))

    def git(self, where, *args):
        return subprocess.run(["git", "-C", str(where), *args], capture_output=True, text=True, env=base.GIT_ENV,
                              check=True).stdout.strip()

    def commit(self, where, name):
        (Path(where) / name).write_text("x", encoding="utf-8")
        self.git(where, "add", name)
        self.git(where, "commit", "--quiet", "-m", name)

    def test_a_root_with_an_untracked_state_folder_fast_forwards(self):
        (self.root / ".umwayi").mkdir()
        (self.root / ".umwayi" / "state.json").write_text("{}", encoding="utf-8")
        self.assertTrue(self.d.care_root())
        self.assertTrue((self.root / "b.txt").exists())
        self.assertFalse([line for line in self.out if "not fast forwarded" in line])

    def test_the_exclude_line_is_written_once(self):
        self.d.care_root()
        self.d.care_root()
        lines = (self.root / ".git" / "info" / "exclude").read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines.count(".umwayi/"), 1)

    def test_a_root_with_no_git_is_left_alone_with_no_crash(self):
        bare = Path(self.tmp.name) / "plain"
        bare.mkdir()
        d = self.driver()
        d.root = bare
        d.care_root()  # must not raise
        self.assertEqual(sorted(p.name for p in bare.iterdir()), [])


class Fakes:
    """The seams of `boot.step`, each a fake. `calls` records what ran."""
    def __init__(self, root):
        self.root, self.out, self.calls, self.logs = Path(root), [], [], []
        self.goals = []
        self.plan_ok_value, self.approved = True, True

    def run(self, argv):
        self.calls.append(("start", argv))
        self.goals.append("G-0001")
        return 0

    def kwargs(self, **over):
        kw = dict(root=self.root, project_id="toy", guides=("guide-a",), panel_approves=False, daily_cap_uu=300, spent_uu=0,
                  today=TODAY, environ={}, kill_stopped=False, stop_asked=False, out=self.out.append,
                  log=lambda *a: self.logs.append(a), run=self.run, plannable=lambda root: 3, no_goal=lambda root: True,
                  guide_of=lambda root, guides: guides[0] if guides else None, goals_of=lambda root: list(self.goals),
                  plan_ok=lambda root, goal: self.plan_ok_value,
                  approve=lambda root, goal, guide, out: self.calls.append(("approve", goal)) or self.approved)
        kw.update(over)
        return kw


class BootTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-boot-")
        self.addCleanup(tmp.cleanup)
        self.f = Fakes(tmp.name)

    def starts(self):
        return [c for c in self.f.calls if c[0] == "start"]

    def test_it_starts_once_with_the_fixed_text_and_not_twice_in_a_day(self):
        self.assertTrue(boot.step(**self.f.kwargs()))
        self.assertEqual(len(self.starts()), 1)
        argv = self.starts()[0][1]
        self.assertIn(boot.BOOT_TEXT, argv)
        self.assertNotIn(first_goal.TEXT, argv)
        self.assertEqual(argv[argv.index("--guide") + 1], "guide-a")
        self.assertEqual(argv[argv.index("--plan-budget-uu") + 1], str(first_goal.PLAN_UU))
        self.assertIn("Boot: no approved goal, starting the first planning goal (plan 20 UU, goal 280 UU).", self.f.out)
        with mock.patch.object(boot, "DAY_LIMIT", True):  # G-0384: the day limit is off by the owner's word; this tests it back on
            self.assertFalse(boot.step(**self.f.kwargs()))
        self.assertEqual(len(self.starts()), 1)
        self.assertTrue((self.f.root / ".umwayi" / f"boot-{TODAY}").exists())

    def test_a_goal_in_play_skips(self):
        self.assertFalse(boot.step(**self.f.kwargs(no_goal=lambda root: False)))
        self.assertEqual(self.starts(), [])

    def test_the_kill_flag_and_the_stop_flag_skip(self):
        self.assertFalse(boot.step(**self.f.kwargs(kill_stopped=True)))
        self.assertFalse(boot.step(**self.f.kwargs(stop_asked=True)))
        self.assertEqual(self.starts(), [])

    def test_no_plannable_rows_skips(self):
        self.assertFalse(boot.step(**self.f.kwargs(plannable=lambda root: 0)))
        self.assertEqual(self.starts(), [])

    def test_a_daily_cap_too_low_or_an_unreadable_spend_skips(self):
        self.assertFalse(boot.step(**self.f.kwargs(spent_uu=100)))
        self.assertFalse(boot.step(**self.f.kwargs(spent_uu=None)))
        self.assertFalse(boot.step(**self.f.kwargs(daily_cap_uu=250)))
        self.assertEqual(self.starts(), [])

    def test_the_switch_off_skips(self):
        self.assertFalse(boot.step(**self.f.kwargs(environ={boot.ENV: "0"})))
        self.assertEqual(self.starts(), [])

    def test_a_plan_that_lists_no_file_is_approved_by_the_driver_with_one_log_row(self):
        self.assertTrue(boot.step(**self.f.kwargs()))
        self.assertIn(("approve", "G-0001"), self.f.calls)
        self.assertEqual(len(self.f.logs), 1)
        self.assertIn("approved by the driver, planning only, no file changed", self.f.logs[0][0])
        self.assertTrue(any("approved by the driver" in line for line in self.f.out))

    def test_a_plan_that_changes_a_file_is_not_approved(self):
        self.f.plan_ok_value = False
        self.assertTrue(boot.step(**self.f.kwargs()))
        self.assertFalse([c for c in self.f.calls if c[0] == "approve"])
        self.assertEqual(self.f.logs, [])
        self.assertIn(boot.LINE_WAITS, self.f.out)
        self.assertTrue(any(first_goal.approve_line("G-0001") in line for line in self.f.out))

    def test_a_refused_approval_leaves_the_plan_waiting(self):
        self.f.approved = False
        boot.step(**self.f.kwargs())
        self.assertIn(boot.LINE_WAITS, self.f.out)
        self.assertEqual(self.f.logs, [])

    def test_a_panel_that_approves_keeps_the_approval(self):
        self.assertTrue(boot.step(**self.f.kwargs(panel_approves=True)))
        self.assertFalse([c for c in self.f.calls if c[0] == "approve"])

    def test_a_fault_names_its_class_and_a_short_redacted_message_and_never_raises(self):
        def boom(argv):
            raise ValueError("bad thing at /home/umwayi-self/root/x with abcdefghijklmnopqrstuvwxyz0123456789 inside\nsecond line")
        self.assertFalse(boot.step(**self.f.kwargs(run=boom)))
        line = [x for x in self.f.out if x.startswith("Boot: it failed")][0]
        self.assertIn("ValueError: bad thing at <path> with <redacted> inside", line)
        self.assertNotIn("second line", line)
        self.assertNotIn("/home/", line)

    def test_it_works_for_a_project_that_is_not_self(self):
        kw = self.f.kwargs(project_id="other", guides=())
        kw["guide_of"] = lambda root, guides: "claude-code-agent"
        self.assertTrue(boot.step(**kw))
        self.assertEqual(self.starts()[0][1][self.starts()[0][1].index("--guide") + 1], "claude-code-agent")

    def test_no_guide_prints_one_line_and_starts_nothing(self):
        self.assertFalse(boot.step(**self.f.kwargs(guide_of=lambda root, guides: None)))
        self.assertIn(boot.LINE_NO_GUIDE, self.f.out)


class DriverWireTests(base.Case):
    def test_the_driver_calls_the_bootstrap_before_asking_about_the_main_goal(self):
        order = []
        d = self.driver()
        d.boot_first_goal = lambda: order.append("boot")
        d.ask_main_goal = lambda: order.append("ask")
        import inspect
        src = inspect.getsource(driver.Driver.run)
        self.assertLess(src.index("boot_first_goal"), src.index("ask_main_goal"))

    def test_a_fault_in_the_wire_never_stops_the_slice(self):
        d = self.driver()
        d.root = Path(self.tmp.name) / "missing"
        self.assertFalse(d.boot_first_goal())


if __name__ == "__main__":
    unittest.main()
