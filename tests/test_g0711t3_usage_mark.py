"""G-0711c T3 (E38-18, e2e38 lines 70, 336, 349, 357): droid read as out of free usage at boot ("no reset time given") was marked for COOL_S
(10 minutes), so a draw 11 minutes later gave it a builder seat and it hit the limit. A boot mark with no reset time lasts the day; one with
a read reset lasts that long."""
import types
import unittest

from deploy import container, signin_assist
from tests.test_g0578_signin_marks import AGENTS, Fixture
from umwayi import roleseats

DAY = 24 * 3600


class UsageHold(unittest.TestCase):
    def test_no_reset_time_is_a_day_and_a_read_reset_is_that_many_hours(self):
        self.assertEqual(container.usage_hold_s(None), DAY)
        self.assertEqual(container.usage_hold_s(("out_of_usage", "", 3)), DAY)
        self.assertEqual(container.usage_hold_s(("out_of_usage", "in about 121 h", 3)), 121 * 3600)
        self.assertEqual(container.usage_hold_s(("out_of_usage", "in about 9999 h", 3)), 7 * DAY)  # a bound
        self.assertEqual(container.usage_hold_s(("out_of_usage", "3pm", 3)), DAY)


class BootMark(Fixture):
    def agents(self):
        return AGENTS + [types.SimpleNamespace(name="droid-a", platform="droid", provider=None)]

    def test_droid_read_out_of_usage_with_no_reset_time_is_still_out_an_hour_later(self):
        out = []
        container.signin_marks(self.project, {"droid": signin_assist.OUT_OF_USAGE}, out.append, load=self.agents, now=1000)
        self.assertEqual(roleseats.not_ready(self.root, now=1000 + 3600, home=self.home), {"droid-a": "usage_limit"})
        self.assertEqual(roleseats.not_ready(self.root, now=1000 + DAY - 5, home=self.home), {"droid-a": "usage_limit"})
        self.assertEqual(roleseats.not_ready(self.root, now=1000 + DAY + 5, home=self.home), {})

    def test_the_mark_function_keeps_a_caller_hold_and_the_old_ten_minutes_without_one(self):
        roleseats.mark_not_ready(self.root, "droid-a", "usage_limit", now=1000, hold_s=5000)
        self.assertEqual(roleseats.not_ready(self.root, now=5999), {"droid-a": "usage_limit"})
        self.assertEqual(roleseats.not_ready(self.root, now=6001), {})
        roleseats.mark_not_ready(self.root, "droid-b", "usage_limit", now=1000)
        self.assertEqual(roleseats.not_ready(self.root, now=1000 + roleseats.COOL_S + 1).get("droid-b"), None)


if __name__ == "__main__":
    unittest.main()
