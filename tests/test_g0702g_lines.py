"""G-0702g (Modal run e2e36): E36-30 the refusal line named `agent <redacted>` for a long agent name; E36-16 and E36-31 the gap line said `0 of 5 open,
held by none` while 10 rows whose plan waits refused a new gap; E36-19 the steps line said `needs owner 9` for waits the panel holds in shadow mode.
Real functions; the queue and the plan lookup are stood in (as in tests/test_g0677r_shadow.py). Each test fails on the code before G-0702g."""
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import driver as drv
from umwayi import gapfeed, needsyou, refusalnote


def row(i):
    return SimpleNamespace(id=f"Q-{i:04d}", title=f"G-M0001 T-01{gapfeed.MARK}fix_cap: x")


class AgentName(unittest.TestCase):
    def test_a_long_agent_name_is_named(self):  # E36-30
        line = refusalnote.describe("u-bedrock-opencode-gptoss120b", "opencode", "builder", 2)
        self.assertIn("agent u-bedrock-opencode-gptoss120b, platform opencode", line)
        self.assertNotIn("<redacted>", line)

    def test_a_short_name_is_still_named(self):
        self.assertIn("agent u-codex, platform", refusalnote.describe("u-codex", "codex", "builder", 2))

    def test_a_key_shaped_token_is_still_masked(self):  # a real key in the agent slot or in the words
        key = "sk-" + "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3zA5"
        self.assertNotIn(key, refusalnote.describe(key, "opencode", "builder", 2))
        self.assertIn("agent <redacted>", refusalnote.describe(key, "opencode", "builder", 2))
        self.assertNotIn(key, refusalnote.describe("u-codex", "codex", "builder", 2, "token " + key))


class GapCount(unittest.TestCase):
    def patched(self, rows, waiting):
        return (mock.patch.object(gapfeed.taskqueue, "open_tasks", lambda r: rows),
                mock.patch.object(gapfeed, "plan_waiting_rows", lambda r: {x.id for x in waiting}))

    def test_ten_waiting_rows_and_no_holder_do_not_refuse(self):  # E36-16: `0 of 5 open, held by none` and a refusal
        rows = [row(i) for i in range(10)]
        a, b = self.patched(rows, rows)
        with a, b:
            self.assertEqual(gapfeed.open_count("r"), 0)
            self.assertFalse(gapfeed.is_full("r"))

    def test_a_refusal_by_the_total_names_the_waiting_rows(self):  # E36-31: the line prints the number that refuses
        rows = [row(i) for i in range(10)]
        a, b = self.patched(rows, rows[2:])  # 2 hold, 8 wait: total 10 refuses
        with a, b:
            self.assertTrue(gapfeed.is_full("r"))
            words = gapfeed.holders("r")
        self.assertIn("8 rows whose plan waits", words)
        self.assertIn("10 of 10 rows in all", words)
        self.assertIn("Q-0000, Q-0001", words)

    def test_five_holders_read_as_before(self):
        rows = [row(i) for i in range(5)]
        a, b = self.patched(rows, [])
        with a, b:
            self.assertEqual(gapfeed.holders("r"), "Q-0000, Q-0001, Q-0002, Q-0003, Q-0004")


class Flow(unittest.TestCase):
    TASKS = {("G-1", "T-01"): "needs owner", ("G-2", "T-01"): "needs owner", ("G-3", "T-01"): "needs owner"}
    REASONS = {("G-1", "T-01"): "fix_cap", ("G-2", "T-01"): "stale", ("G-3", "T-01"): "ask"}

    def test_shadow_mode_names_the_panel_holds(self):  # E36-19
        text = drv.Driver._flow_names(self.TASKS, self.REASONS, True)
        self.assertEqual(text, " Waiting: panel holds 3 (ask 1, fix_cap 1, stale 1).")

    def test_owner_mode_is_as_before(self):
        self.assertEqual(drv.Driver._flow_names(self.TASKS, self.REASONS), " Waiting: needs owner 3 (ask 1, fix_cap 1, stale 1).")

    def test_a_kept_cause_stays_needs_owner_in_shadow_mode(self):
        got = drv.Driver._flow_names({("G-1", "T-01"): "needs owner"}, {("G-1", "T-01"): "dirty"}, True)  # N-40: pr_closed is the panel's now (a main check, else a gap row)
        self.assertEqual(got, " Waiting: needs owner 1 (dirty 1).")
        routed = drv.Driver._flow_names({("G-1", "T-01"): "needs owner"}, {("G-1", "T-01"): "pr_closed"}, True)
        self.assertEqual(routed, " Waiting: panel holds 1 (pr_closed 1).")

    def test_worktree_not_made_is_a_gap_in_shadow_mode(self):
        self.assertIn("worktree_not_made", needsyou.SHADOW_ROUTED)
        self.assertEqual(gapfeed.SHADOW_CAUSES["worktree_not_made"], "config")


if __name__ == "__main__":
    unittest.main()
