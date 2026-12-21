"""G-0401 (Q-1155): at the start of a slice each plan that waits goes through the panel vote again by itself, once a goal and a
day, before Boot. The panel never approves below `panel_after` (the same step as `vote_waiting`), a refused or old plan is
stopped, a silent vote stops nothing. Fakes only."""
import dataclasses
import inspect
import unittest
from unittest import mock

from deploy import driver, rootstate
from tests.test_deploy_driver import Case, PROJECT
from umwayi import goalstate as gs


class RevetTests(Case):
    def setUp(self):
        super().setUp()
        self.votes, self.stops = [], []
        from deploy import shadow as sh
        table = {"a": "claude-code", "b": "muse", "c": "opencode"}
        ok = mock.patch.object(sh, "platforms_of", lambda root, names: [table.get(n) for n in names])
        ok.start()
        self.addCleanup(ok.stop)
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / "root").mkdir(parents=True, exist_ok=True)
        for asked in (mock.patch.object(rootstate, "read", return_value=rootstate.RootState(False, 0, (), {}, ("G-0007", "G-0003"), {})),
                      mock.patch.object(gs, "read_goal", return_value={"guide": "a", "builder": "b"})):
            asked.start()
            self.addCleanup(asked.stop)

    def plan(self, word="owner"):
        def fake(root, goal, guide, names, **kw):
            self.votes.append((goal, guide, kw.get("auto"), kw.get("needed"), kw.get("shadow_file").name))
            return word
        return fake

    def d(self, **project):
        base = dataclasses.replace(PROJECT, panel=("a", "b", "c"), **project)
        return self.driver(base, goal_stop=lambda root, goal: self.stops.append(goal) or True)

    def lines(self):
        return [x for x in self.out if "Re-vet" in x]

    def test_a_waiting_plan_is_voted_again_once_a_day_newest_first(self):
        d = self.d()
        self.assertEqual(d.revet_plans(plan=self.plan()), 2)
        self.assertEqual([v[0] for v in self.votes], ["G-0007", "G-0003"])
        self.assertEqual(self.lines()[0], "Re-vet: 2 waiting plans, 2 voted, 0 stopped.")
        self.assertIn("Re-vet: goal G-0007 plan voted again, result owner.", self.lines())
        self.votes.clear()
        self.out.clear()
        self.assertEqual(self.d().revet_plans(plan=self.plan()), 0)  # a second slice the same day votes nothing
        self.assertEqual(self.votes, [])
        self.assertEqual(self.lines(), [])

    def test_the_same_step_and_the_same_rule_as_vote_waiting_so_the_panel_never_approves_below_panel_after(self):
        d = self.d(panel_approves=True, panel_after=7)
        d.revet_plans(plan=self.plan())
        self.assertEqual(self.votes[0][2:], (True, 7, driver.SHADOW_FILE))
        src = inspect.getsource(driver.Driver.revet_plans)
        self.assertIn("panelstep.plan", src)
        self.assertNotIn("approve(", src)  # it approves nothing itself: the step does, with its own gates

    def test_no_waiting_plan_means_no_vote_and_no_line(self):
        with mock.patch.object(rootstate, "read", return_value=rootstate.RootState(False, 0, (), {}, (), {})):
            self.assertEqual(self.d().revet_plans(plan=self.plan()), 0)
        self.assertEqual((self.votes, self.lines()), ([], []))

    def test_a_plan_the_judges_refuse_is_stopped_when_the_panel_acts_and_only_then(self):
        self.assertEqual(self.d(panel_approves=True).revet_plans(plan=self.plan("refuse")), 2)
        self.assertEqual(self.stops, ["G-0007", "G-0003"])
        self.assertIn("Re-vet: goal G-0007 stopped by the panel (judges_refuse).", self.lines())
        self.assertEqual(self.lines()[0], "Re-vet: 2 waiting plans, 2 voted, 2 stopped.")

    def test_a_vote_that_only_votes_stops_nothing(self):
        self.d().revet_plans(plan=self.plan("refuse"))  # panel_approves is not set: shadow mode
        self.assertEqual(self.stops, [])

    def test_a_silent_or_split_vote_leaves_the_plan_waiting(self):
        for word in ("owner", "approve"):
            self.out.clear()
            self.stops.clear()
            (self.home / "root" / ".umwayi" / f"revet-{self.driver().today()}").unlink(missing_ok=True)
            self.d(panel_approves=True).revet_plans(plan=self.plan(word))
            self.assertEqual(self.stops, [])

    def test_a_plan_that_waited_more_than_three_days_is_stopped_by_the_panel_without_a_vote(self):
        d = self.d(panel_approves=True)
        with mock.patch.object(driver.Driver, "_plan_age_days", return_value=driver.REVET_MAX_DAYS + 0.5):
            self.assertEqual(d.revet_plans(plan=self.plan()), 0)
        self.assertEqual(self.votes, [])
        self.assertEqual(self.stops, ["G-0007", "G-0003"])
        self.assertIn("Re-vet: goal G-0007 stopped by the panel (plan_old).", self.lines())
        self.assertEqual(self.lines()[0], "Re-vet: 2 waiting plans, 0 voted, 2 stopped.")

    def test_an_old_plan_is_only_voted_when_the_panel_does_not_act(self):
        with mock.patch.object(driver.Driver, "_plan_age_days", return_value=9.0):
            self.d().revet_plans(plan=self.plan())
        self.assertEqual(self.stops, [])
        self.assertEqual(len(self.votes), 2)

    def test_a_marker_that_cannot_be_read_votes_nothing(self):
        d = self.d()
        marker = d._revet_marker()
        marker.mkdir(parents=True)  # a folder where the file should be
        self.assertEqual(d.revet_plans(plan=self.plan()), 0)
        self.assertEqual(self.votes, [])

    def test_a_panel_that_is_too_small_or_a_stop_flag_votes_nothing(self):
        self.assertEqual(self.driver(PROJECT).revet_plans(plan=self.plan()), 0)
        self.assertEqual(self.votes, [])

    def test_limits_paused_does_not_matter(self):
        d = self.driver(dataclasses.replace(PROJECT, panel=("a", "b", "c")), environ={"UMWAYI_LIMITS_PAUSED": "1"},
                        goal_stop=lambda root, goal: True)
        self.assertEqual(d.revet_plans(plan=self.plan()), 2)

    def test_a_fault_is_said_by_its_class_and_never_stops_the_slice(self):
        def boom(*a, **kw):
            raise ValueError("SECRET text")
        self.assertEqual(self.d().revet_plans(plan=boom), 0)
        self.assertTrue(any("could not be voted again (fault ValueError)" in x for x in self.out))
        self.assertFalse(any("SECRET" in x for x in self.out))

    def test_it_runs_after_the_old_plan_stop_and_before_boot_in_the_slice(self):
        src = inspect.getsource(driver.Driver.run)
        self.assertLess(src.index("self.stop_old_plans()"), src.index("self.revet_plans()"))
        self.assertLess(src.index("self.revet_plans()"), src.index("self.boot_first_goal()"))


if __name__ == "__main__":
    unittest.main()
