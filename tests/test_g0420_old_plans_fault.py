"""G-0420 (e2e two, 2026-12-21): `old plans could not be looked for (fault ValueError)` on Modal, whose goal ids are `G-M0011`.
The old code did `int(name.split("-", 1)[1])` and `int("M0011")` raised. Fakes only."""
from unittest import mock

from deploy import rootstate
from tests import test_deploy_driver as base


class OldPlansSideTests(base.Case):
    def old(self, approved, plans):
        from umwayi import goalstate as gs
        state = rootstate.RootState(False, 0, (), {}, tuple(plans), {})
        with mock.patch.object(rootstate, "read", lambda root, day: state), \
                mock.patch.object(gs, "list_goals", lambda root: sorted(approved)), \
                mock.patch.object(gs, "read_goal", lambda root, name: {"approved": approved[name]}):
            d = self.driver(goal_stop=lambda root, goal: True)
            return d.old_plans(), d.stop_old_plans()

    def test_a_modal_goal_id_does_not_raise_and_old_plans_are_found_per_side(self):
        approved = {"G-M0003": False, "G-M0005": True, "G-M0008": False}
        found, stopped = self.old(approved, ("G-M0003", "G-M0008"))
        self.assertEqual(found, ["G-M0003"])
        self.assertEqual(stopped, ["G-M0003"])
        self.assertFalse([ln for ln in self.out if "could not be looked for" in ln])

    def test_a_plan_of_another_side_is_not_old_for_a_goal_that_side_did_not_approve(self):
        approved = {"G-0001": False, "G-M0005": True}
        found, _ = self.old(approved, ("G-0001",))
        self.assertEqual(found, [])

    def test_the_old_numeric_ids_still_work(self):
        approved = {"G-0001": False, "G-0002": False, "G-0003": True, "G-0004": False}
        found, _ = self.old(approved, ("G-0001", "G-0002", "G-0004"))
        self.assertEqual(found, ["G-0001", "G-0002"])

    def test_an_id_that_is_not_a_goal_id_is_ignored_not_a_fault(self):
        approved = {"G-0003": True}
        found, _ = self.old(approved, ("odd-name", "G-0001"))
        self.assertEqual(found, ["G-0001"])
        self.assertFalse([ln for ln in self.out if "could not be looked for" in ln])
