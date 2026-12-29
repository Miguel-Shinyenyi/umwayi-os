"""Q-1934 and Q-1935 (e2e56 scan). A usage pause tries the swap again each minute and holds no file line; the base run of the
nearby tests runs only the modules that failed on the branch. Fakes: a fake clock, a fake swap, scratch git repos."""
import contextlib
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tests import test_g0714a_nearby_tests as nt
from umwayi import goalfiles, goalrun, goalstate as gs, logwrite, usagepause


class Clock:
    def __init__(self):
        self.t = 1_800_000_000
        self.slept = 0

    def now(self):
        return self.t

    def when(self):
        return "2026-12-29T08:20:01Z"

    def sleep(self, s):
        self.t += s
        self.slept += s


class FakeRun:
    usage_pause = goalrun._Run.usage_pause
    pause_marker = getattr(goalrun._Run, "pause_marker", lambda self, wait: None)  # absent before Q-1934

    def __init__(self, root):
        self.root, self.goal, self.task, self.said = root, "G-0001", "T-01", []
        self.env = SimpleNamespace(now=lambda: 0, when=lambda: "", sleep=lambda s: None, stop=threading.Event())

    def locked(self):
        return contextlib.nullcontext()

    def task_or_none(self):
        return self.task

    def say(self, line):
        self.said.append(line)

    def goal_stopped(self):
        return False


class Pause(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "goals" / "G-0001").mkdir(parents=True)
        self.clock = Clock()
        self.run = FakeRun(self.root)
        self.run.env = SimpleNamespace(now=self.clock.now, when=self.clock.when, sleep=self.clock.sleep, stop=threading.Event())
        for p in (mock.patch.object(logwrite, "append"), mock.patch.object(goalrun, "end_ask_stops", return_value=False),
                  mock.patch.object(goalrun.kill, "state", return_value=None), mock.patch.object(goalrun.kill, "stopped", return_value=False),
                  mock.patch.object(goalrun, "_time_up", return_value=False),
                  mock.patch.object(gs, "goal_dir", side_effect=lambda r, g: Path(r) / "goals" / g)):
            p.start()
            self.addCleanup(p.stop)

    def test_the_swap_is_tried_again_each_minute_and_ends_the_wait_when_it_works(self):
        calls = []

        def retry():
            calls.append(self.clock.slept)
            return ("argv", "prompt", 5, 0, "qwen-next") if len(calls) == 3 else None

        got = self.run.usage_pause("builder", 1, 0, retry=retry)
        self.assertIsNone(got)
        self.assertEqual(calls, [60, 120, 180])  # not 1800 s of waiting: the third try swapped
        self.assertEqual(self.run.__dict__["_pause_took"][4], "qwen-next")
        self.assertLess(self.clock.slept, 200)
        self.assertTrue(any("pause of goal G-0001 ended" in s for s in self.run.said))

    def test_with_no_swap_the_wait_runs_its_whole_length_and_keeps_the_pause_line(self):
        got = self.run.usage_pause("builder", 2, 0, retry=lambda: None)
        self.assertIsNone(got)
        self.assertEqual(self.clock.slept, usagepause.PAUSE_S)
        self.assertNotIn("_pause_took", self.run.__dict__)
        self.assertIn(f"Pause 2 of {usagepause.MAX_PAUSES}", self.run.said[0])

    def test_the_marker_holds_no_line_for_other_goals_while_it_waits_and_is_gone_after(self):
        seen = []

        def retry():
            seen.append((gs.pause_path(self.root, "G-0001", "T-01").exists(),
                         goalfiles.lets_go(self.root, "G-0001", "T-01", "running", now=self.clock.now())))
            return None

        self.run.usage_pause("builder", 1, 0, retry=retry)
        self.assertEqual(seen[0], (True, True))
        self.assertFalse(gs.pause_path(self.root, "G-0001", "T-01").exists())
        self.assertFalse(goalfiles.paused_at_limit(self.root, "G-0001", "T-01", now=self.clock.now()))

    def test_a_marker_a_crash_left_stops_counting_after_its_wake_time(self):
        gs.pause_path(self.root, "G-0001", "T-01").write_text("1000", encoding="utf-8")
        self.assertTrue(goalfiles.paused_at_limit(self.root, "G-0001", "T-01", now=1050))
        self.assertFalse(goalfiles.paused_at_limit(self.root, "G-0001", "T-01", now=1100))


class BaseRun(unittest.TestCase):
    def test_failing_modules_cuts_names_to_their_modules_in_run_order(self):
        modules = [f"tests.test_m{i}" for i in range(40)]
        names = ["tests.test_m7.T.test_a", "tests.test_m3.T.test_b", "tests.test_m7.T.test_c"]
        self.assertEqual(goalrun._Run.failing_modules(names, modules), ["tests.test_m3", "tests.test_m7"])
        self.assertEqual(goalrun._Run.failing_modules(["no names here"], modules), modules)  # nothing named: all, as before

    def test_the_base_run_holds_only_the_failing_modules(self):
        more = "import unittest\nfrom lib import widget\n\n\nclass M(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(widget.line())\n"
        tmp, root, base = nt.scratch({"test_widget_more.py": more})
        self.addCleanup(tmp.cleanup)
        nt.rename_line(root)
        calls = []
        real = goalrun._run_batches
        with mock.patch.object(goalrun, "_run_batches", side_effect=lambda modules, *a, **k: calls.append(list(modules)) or real(modules, *a, **k)):
            stub = nt.run_step(root, base, nt.FULL)
        self.assertEqual(stub.ended[0], "nearby_tests")
        self.assertGreaterEqual(len(calls), 2)
        branch, base_run = calls[0], calls[1]
        self.assertGreater(len(branch), 1)
        self.assertEqual(base_run, ["tests.test_widget_log"])  # the passing modules are not run again on the base


if __name__ == "__main__":
    unittest.main()
