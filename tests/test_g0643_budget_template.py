"""G-0643: the task budget falls back to what finished tasks really cost, the Goal PR cost line says over, a proxy call line names the agent. Fakes only."""
from __future__ import annotations

import time
import unittest

from deploy import bedrockproxy as bp
from tests.test_g0560_bedrock_proxy import GPT_PATH, LOCAL, ProxyBase
from umwayi import goalcost, proxyaccess, taskuu


class FallbackTests(unittest.TestCase):
    def test_fewer_than_five_use_the_highest_observed(self):
        self.assertEqual(taskuu.fallback([440, 90], 120), 440)
        self.assertEqual(taskuu.fallback([40], 120), 120, "never under the floor")
        self.assertEqual(taskuu.fallback([900], 120), 600, "never over the ceiling")
        self.assertEqual(taskuu.fallback([900], 700), 700)

    def test_five_or_more_use_the_median(self):
        self.assertEqual(taskuu.fallback([100, 200, 300, 400, 500, 900], 120), 300)

    def test_nothing_observed_keeps_the_floor(self):
        self.assertEqual(taskuu.fallback([], 120), 120)

    def test_the_e2e29_case(self):
        """0 past tasks of size class 1-3 used the template 120; a task then cost 440."""
        self.assertEqual(taskuu.choose([], 120), 120)
        self.assertEqual(taskuu.fallback([440], 120), 440)


class LineTests(unittest.TestCase):
    def test_the_log_line_says_where_the_figure_came_from(self):
        line = taskuu.log_line("G-M0116", "T-01", 440, 0, "1-3", 120, [440, 90])
        self.assertEqual(line, "Panel: task budget G-M0116 T-01 440 UU (the highest of 2 past tasks of any size class; 0 of size class 1-3, 5 are needed)")
        self.assertIn("the approval template's value: 0 past tasks", taskuu.log_line("G", "T-01", 120, 0, "1-3", 120, []))

    def test_goal_pr_cost_marks_over(self):
        class Fake:
            pass
        orig = goalcost.entries
        goalcost.entries = lambda root, day: [("G-M0110", "T-01", 440, 120), ("G-M0111", "T-01", 50, 120)]
        try:
            self.assertEqual(goalcost.cost_line("r", "d"),
                             "Goal PR cost: G-M0110 T-01 440 of 120 UU (over), G-M0111 T-01 50 of 120 UU; total of these tasks 490 UU")  # G-0671m (B41): on purpose, the total is of the listed tasks
        finally:
            goalcost.entries = orig


class LabelTests(unittest.TestCase):
    def test_the_token_carries_run_and_agent(self):
        env = {proxyaccess.URL_ENV: "http://127.0.0.1:41234", proxyaccess.TOKEN_ENV: "T" * 24}
        self.assertEqual(proxyaccess.found(env, "r-1", "u-nova")[1], "T" * 24 + "~r-1~u-nova")
        self.assertEqual(proxyaccess.found(env, None, "u-nova")[1], "T" * 24 + "~~u-nova")
        self.assertEqual(proxyaccess.found(env, "r-1")[1], "T" * 24 + "~r-1")
        self.assertEqual(proxyaccess.found(env, None, "bad name")[1], "T" * 24)
        for token in ("T" * 24 + "~r-1~u-nova", "T" * 24 + "~~u-nova", "T" * 24 + "~r-1", "T" * 24):
            self.assertTrue(proxyaccess.ENDPOINT.fullmatch(f"http://127.0.0.1:41234/p/{token}"), token)


class ProxyLineTests(ProxyBase):
    def waits(self, n):
        for _ in range(100):
            if len([x for x in self.logs if " call " in x]) >= n:
                break
            time.sleep(0.05)

    def test_a_call_line_names_the_agent_and_the_run_cap_is_per_run_word(self):
        self.call(f"/model/{GPT_PATH}/converse-stream", token=f"{LOCAL}~~u-nova")
        self.call(f"/model/{GPT_PATH}/converse-stream", token=f"{LOCAL}~runB~u-qwen")
        self.waits(2)
        calls = [x for x in self.logs if " call " in x]
        self.assertRegex(calls[0], r"^Bedrock proxy: \d{4}-\d\d-\d\d \d\d:\d\d:\d\d call 1 agent u-nova .*converse-stream 200$")
        self.assertRegex(calls[1], r"^Bedrock proxy: \d{4}-\d\d-\d\d \d\d:\d\d:\d\d call 2 run runB agent u-qwen .*converse-stream 200$")
        self.assertEqual(bp.NO_RUN in self.proxy.runs, True)
        self.assertIn("runB", self.proxy.runs)


if __name__ == "__main__":
    unittest.main()
