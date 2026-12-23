"""G-0397 (Q-1137, Q-1138, Q-1140): the evidence for why a plan failed on Modal. Q-1138: one line after a plan refused as
`builder` with the helper's exit code, seconds, requests, usage limit words and a fixed class. Q-1140: every
`agent_cannot_be_gated` path that printed no reason prints one fixed line first. Q-1137: Boot stops its own goal that got
no plan. Fakes only; never the helper's text."""
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import boot
from tests.test_g0343_first_goal_bootstrap import Fakes, TODAY
from umwayi import goalrun, runlock
from umwayi.errors import ConfigError


class Finished(Exception):
    pass


def ns(said, **more):
    def finish(word):
        raise Finished(word)
    base = dict(say=said.append, finish=finish, root="/nowhere", goal="G-0001", task="T-01",
                env=types.SimpleNamespace(when=lambda: "2026-12-21", busy_wait=0, sleep=lambda s: None))
    base.update(more)
    return types.SimpleNamespace(**base)


class OutcomeLineTests(unittest.TestCase):
    def line(self, code=2, why=None, usage=None, seconds=12.7, requests=0):
        res = types.SimpleNamespace(code=code, why=why, reader=types.SimpleNamespace(usage=usage))
        return goalrun.guide_outcome_line("G-M0007", res, seconds, requests)

    def test_an_exit_code_with_no_requests(self):
        self.assertEqual(self.line(), "Goal G-M0007: the guide run ended with exit code 2 after 12 s, 0 requests, usage limit words no, class exit_code, exit class other.")  # G-0430: a bad exit names its class

    def test_a_usage_limit_line_seen_says_yes_and_the_class(self):
        text = self.line(code=1, usage=0)
        self.assertIn("usage limit words yes", text)
        self.assertIn("class usage_limit", text)

    def test_a_stopped_run_names_why_and_a_run_that_never_ran_says_none(self):
        self.assertIn("class stopped_stalled", self.line(code=None, why="stalled"))
        self.assertIn("exit code none", self.line(code=None))
        self.assertIn("class never_ran", self.line(code=None))

    def test_unknown_requests_and_no_reader_and_a_bool_code_do_not_raise(self):
        res = types.SimpleNamespace(code=True, why=None)
        text = goalrun.guide_outcome_line("G-1", res, -3, None)
        self.assertIn("unknown requests", text)
        self.assertIn("after 0 s", text)

    def test_it_never_holds_the_helper_text(self):
        res = types.SimpleNamespace(code=2, why=None, reader=types.SimpleNamespace(usage=None, tagged_text=lambda: "SECRET words"))
        self.assertNotIn("SECRET", goalrun.guide_outcome_line("G-1", res, 1, 0))

    def test_the_plan_run_says_it_only_for_a_plan_refused_as_builder(self):
        src = Path(goalrun.__file__).read_text(encoding="utf-8")
        self.assertIn('if word in ("builder", "usagelimit"):  # G-0397 (Q-1138)', src)  # G-0532: a plan that ended at the usage limit is told the same way


class GateLineTests(unittest.TestCase):
    def test_no_gate_finish_is_silent_any_more(self):
        src = Path(goalrun.__file__).read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(src):
            if 'self.finish("agent_cannot_be_gated")' in line:
                self.assertIn("self.say(", "\n".join(src[max(0, i - 3):i]), f"line {i + 1} finishes with no reason line")

    def test_units_that_cannot_be_read_say_so_in_all_three_step_budgets(self):
        for cls in (goalrun._Run, goalrun._FixRun, goalrun._PlanRun):
            said = []
            with mock.patch.object(goalrun.units, "load", side_effect=ConfigError("units.yaml is broken")):
                with self.assertRaises(Finished) as cm:
                    cls.step_budget(ns(said), "guide", "agent-a", "claude-code")
            self.assertEqual(str(cm.exception), "agent_cannot_be_gated")
            self.assertEqual(len(said), 1, cls.__name__)
            self.assertTrue(said[0].startswith("Gate: units.yaml could not be read"), said[0])

    def test_a_run_lock_that_cannot_be_used_says_so(self):
        said = []
        with mock.patch.object(goalrun.runlock, "held", side_effect=runlock.RunLockUnavailable("x")):
            with self.assertRaises(Finished):
                goalrun._Run.step_lock(ns(said))
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].startswith("Gate: the run lock cannot be used here"))
        self.assertNotIn("—", said[0])

    def test_a_scope_file_that_cannot_be_written_says_the_error_class_only(self):
        said = []
        tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        with mock.patch.object(goalrun.gs, "goal_dir", return_value=Path(tmp) / "no-such-folder"):
            with mock.patch("umwayi.scope.make", return_value=b"{}"):
                with self.assertRaises(Finished):
                    goalrun._Run.write_scope(ns(said, worktree="/nowhere"), "builder", "claude-code", ["a.py"], ())
        self.assertEqual(said, ["Gate: the scope file of the run could not be written (FileNotFoundError), so no run starts."])


class BootStopTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-boot97-")
        self.addCleanup(tmp.cleanup)
        self.f = Fakes(tmp.name)
        self.stops = []

    def failing_run(self, argv):
        self.f.calls.append(("start", argv))
        self.f.goals.append("G-0001")
        return 2

    def kw(self, rc=0):
        return self.f.kwargs(run=self.failing_run, stop=lambda argv: self.stops.append(argv) or rc)

    def test_a_goal_with_no_plan_is_stopped_by_boot_and_it_says_so(self):
        self.assertTrue(boot.step(**self.kw()))
        self.assertEqual(len(self.stops), 1)
        self.assertEqual(self.stops[0][-3:], ["goal", "stop", "G-0001"])
        self.assertIn("--root", self.stops[0])
        self.assertIn(boot.LINE_STOPPED.format(goal="G-0001"), self.f.out)
        self.assertFalse(any("left unplanned" in ln for ln in self.f.out))

    def test_the_marker_is_removed_and_the_start_still_counts(self):
        boot.step(**self.kw())
        self.assertFalse((Path(self.f.root) / ".umwayi" / f"boot-{TODAY}").exists())
        self.assertEqual((Path(self.f.root) / ".umwayi" / f"boot-count-{TODAY}").read_text(encoding="ascii").strip(), "1")

    def test_a_stop_that_fails_says_the_code_and_what_to_run(self):
        boot.step(**self.kw(rc=3))
        self.assertTrue(any("`goal stop G-0001` ended with code 3" in ln for ln in self.f.out))

    def test_no_stop_seam_keeps_the_old_line(self):
        boot.step(**self.f.kwargs(run=self.failing_run))
        self.assertTrue(any("G-0001 was made but has no plan" in ln and "left unplanned" in ln for ln in self.f.out))

    def test_a_goal_that_planned_is_not_stopped(self):
        boot.step(**self.f.kwargs(stop=lambda argv: self.stops.append(argv) or 0))
        self.assertEqual(self.stops, [])

    def test_the_driver_gives_boot_the_same_runner_for_the_stop(self):
        text = (Path(boot.__file__).parent / "driver.py").read_text(encoding="utf-8")
        self.assertIn('seams.setdefault("stop", start)', text)


if __name__ == "__main__":
    unittest.main()
