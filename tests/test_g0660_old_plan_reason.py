"""G-0660 (e2e30 read1 #17): "2 old plan(s) that were never approved were stopped: G-M0111, G-M0113." said no reason for a plan. Each
stopped old plan now gets one line with its reason. Fakes only."""
from unittest import mock

from tests import test_deploy_driver as base


class OldPlanReason(base.Case):
    def test_an_old_plan_is_stopped_with_its_reason_in_one_line(self):
        d = self.driver(goal_stop=lambda root, goal: True)
        with mock.patch.object(type(d), "old_plans", lambda self: ["G-0001"]), mock.patch.object(type(d), "unplanned_goals", lambda self: []):
            self.assertEqual(d.stop_old_plans(), ["G-0001"])
        self.assertTrue(any("goal G-0001 had a plan that waited for approval, and a goal with a higher number was approved since, so the panel stopped it." in x
                            for x in self.out), self.out)
