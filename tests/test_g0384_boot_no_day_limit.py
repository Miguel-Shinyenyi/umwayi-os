"""G-0384 (owner, 2026-12-20): the once a day limit of Boot is off until the loop works perfectly.

Q-1117 (the old plans fault says its class), Q-1118 (a seed step that is on and idle says so), Q-1119 (the skip line
for the day marker says when it was made and prints the rm line). Fakes only: no helper runs, no goal command starts."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import boot, driver, seedgoal, seedqueue
from tests import test_deploy_driver as base
from tests.test_g0343_first_goal_bootstrap import Fakes, TODAY


def marker_of(f, text=TODAY + "\n"):
    marker = Path(f.root) / ".umwayi" / f"boot-{TODAY}"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(text, encoding="utf-8")
    return marker


class DayLimitOffTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-boot84-")
        self.addCleanup(tmp.cleanup)
        self.f = Fakes(tmp.name)

    def starts(self):
        return [c for c in self.f.calls if c[0] == "start"]

    def test_the_constant_is_off_and_says_who_decided_it(self):
        self.assertIs(boot.DAY_LIMIT, False)
        text = Path(boot.__file__).read_text(encoding="utf-8")
        self.assertIn("The owner, 2026-12-20", text)
        self.assertIn("Set it True to return it", text)

    def test_a_marker_of_today_does_not_stop_a_try_when_the_limit_is_off(self):
        marker_of(self.f)
        self.assertTrue(boot.step(**self.f.kwargs(panel_approves=True)))
        self.assertEqual(len(self.starts()), 1)
        self.assertFalse([line for line in self.f.out if "already made today" in line])

    def test_a_try_still_writes_the_marker_with_a_time_so_the_limit_can_return(self):
        self.assertTrue(boot.step(**self.f.kwargs(panel_approves=True)))
        lines = (Path(self.f.root) / ".umwayi" / f"boot-{TODAY}").read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0], TODAY)
        self.assertRegex(lines[1], r"^at \d\d:\d\d:\d\dZ$")

    def test_with_the_limit_back_a_marker_of_today_skips_and_says_when_and_how_to_remove_it(self):
        marker_of(self.f, TODAY + "\nat 17:21:05Z\n")
        with mock.patch.object(boot, "DAY_LIMIT", True):
            self.assertFalse(boot.step(**self.f.kwargs()))
        self.assertEqual(self.starts(), [])
        line = [ln for ln in self.f.out if "already made today" in ln][0]
        self.assertIn("made at 17:21:05Z", line)
        self.assertIn(f"rm .umwayi/boot-{TODAY}", line)

    def test_an_older_marker_with_only_the_date_says_its_time_was_not_recorded(self):
        marker_of(self.f)
        with mock.patch.object(boot, "DAY_LIMIT", True):
            self.assertFalse(boot.step(**self.f.kwargs()))
        line = [ln for ln in self.f.out if "already made today" in ln][0]
        self.assertIn("its time was not recorded", line)

    def test_a_marker_text_never_reaches_the_line(self):
        marker_of(self.f, TODAY + "\nat sk-ABCDEF0123456789\n")
        with mock.patch.object(boot, "DAY_LIMIT", True):
            boot.step(**self.f.kwargs())
        self.assertNotIn("sk-ABCDEF", " ".join(self.f.out))

    def test_every_other_guard_still_holds_with_a_marker_present_and_the_limit_off(self):
        marker_of(self.f)
        cases = [dict(no_goal=lambda root: False), dict(kill_stopped=True), dict(stop_asked=True),
                 dict(spent_uu=100), dict(plannable=lambda root: 0), dict(environ={boot.ENV: "0"}),
                 dict(guide_of=lambda root, guides: None)]
        for over in cases:
            with self.subTest(over=list(over)):
                self.assertFalse(boot.step(**self.f.kwargs(**over)))
        self.assertEqual(self.starts(), [])


class OpenModeCapTests(unittest.TestCase):
    """The daily cap check of Boot follows open mode, as `Driver.over_cap` does."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-boot84b-")
        self.addCleanup(tmp.cleanup)
        self.f = Fakes(tmp.name)

    def go(self, open_on, **over):
        self.f.out.clear()
        started = boot.step(**self.f.kwargs(open_mode=lambda root: open_on, **over))
        return started, [ln for ln in self.f.out if ln.startswith("Boot: skipped")]

    def test_open_mode_on_lets_boot_start_with_the_spend_over_the_cap(self):
        started, lines = self.go(True, spent_uu=290, panel_approves=True)
        self.assertTrue(started)
        self.assertEqual(lines, [])

    def test_open_mode_off_still_skips_and_says_the_numbers(self):
        started, lines = self.go(False, spent_uu=290)
        self.assertFalse(started)
        need = boot.first_goal.TOTAL_UU
        self.assertEqual(lines, [f"Boot: skipped, the daily cap leaves no room (spent 290 UU, the first goal needs {need} UU, "
                                 "the cap is 300 UU)."])

    def test_an_unreadable_spend_skips_in_both_modes_with_its_own_line(self):
        for mode in (True, False):
            with self.subTest(open_mode=mode):
                started, lines = self.go(mode, spent_uu=None)
                self.assertFalse(started)
                self.assertEqual(lines, ["Boot: skipped, the spend could not be read."])

    def test_the_default_reads_the_open_mode_call_the_driver_uses(self):
        with mock.patch("umwayi.budget.open_mode", return_value=True) as om:
            self.assertTrue(boot._open_mode(self.f.root))
        om.assert_called_once()


class OneTryPerSliceTests(base.Case):
    def test_the_driver_makes_one_boot_try_per_slice(self):
        d = self.driver()
        with mock.patch.object(boot, "step", return_value=True) as step:
            self.assertTrue(d.boot_first_goal())
            self.assertFalse(d.boot_first_goal())
        self.assertEqual(step.call_count, 1)
        self.assertTrue([line for line in self.out if boot.LINE_SKIP_SLICE in line])

    def test_a_new_driver_is_a_new_slice(self):
        with mock.patch.object(boot, "step", return_value=True) as step:
            self.driver().boot_first_goal()
            self.driver().boot_first_goal()
        self.assertEqual(step.call_count, 2)


class OldPlansFaultTests(base.Case):
    def test_the_fault_line_carries_the_class_and_never_the_text(self):
        d = self.driver()
        with mock.patch.object(d, "old_plans", side_effect=RuntimeError("secret text in the message")):
            d.stop_old_plans()
        line = [ln for ln in self.out if "old plans could not be looked for" in ln][0]
        self.assertIn("fault RuntimeError", line)
        self.assertNotIn("secret", line)


class SeedIdleLineTests(base.Case):
    def run_step(self, which, word, env):
        d = self.driver(environ={**{"x": "y"}, **env})
        self.home.mkdir(parents=True, exist_ok=True)
        if which == "goal":
            with mock.patch.object(seedgoal, "step", return_value=word):
                d.push_seeded_main_goal()
        else:
            with mock.patch.object(seedqueue, "step", return_value=word):
                d.push_seeded_queue()
        return [line for line in self.out if "seed_" in line]

    def test_seed_goal_on_and_idle_says_so(self):
        lines = self.run_step("goal", "none", {"UMWAYI_SEED_GOAL": "1"})
        self.assertEqual(lines, ["Project toy: seed_goal: nothing to seed (no seeded main goal waits)"])

    def test_seed_goal_on_and_already_pushed_says_so(self):
        lines = self.run_step("goal", "same", {"UMWAYI_SEED_GOAL": "1"})
        self.assertEqual(len(lines), 1)
        self.assertIn("pushed before", lines[0])

    def test_seed_goal_off_says_nothing(self):
        self.assertEqual(self.run_step("goal", "none", {}), [])
        self.assertEqual(self.run_step("goal", "none", {"UMWAYI_SEED_GOAL": "0"}), [])

    def test_seed_queue_on_and_idle_or_stopped_says_so(self):
        self.assertEqual(self.run_step("queue", "none", {"UMWAYI_SEED_QUEUE": "1"}),
                         ["Project toy: seed_queue: nothing to start (no seeded queue waits)"])
        self.out.clear()
        lines = self.run_step("queue", "stopped", {"UMWAYI_SEED_QUEUE": "1"})
        self.assertEqual(len(lines), 1)
        self.assertIn("stop flag", lines[0])

    def test_seed_queue_off_says_nothing_and_a_pushed_word_adds_no_idle_line(self):
        self.assertEqual(self.run_step("queue", "none", {}), [])
        self.assertEqual(self.run_step("queue", "pushed", {"UMWAYI_SEED_QUEUE": "1"}), [])
        self.assertEqual(self.run_step("goal", "pushed", {"UMWAYI_SEED_GOAL": "1"}), [])


if __name__ == "__main__":
    unittest.main()
