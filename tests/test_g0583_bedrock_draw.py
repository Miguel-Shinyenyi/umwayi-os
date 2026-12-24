"""G-0583: the builder draw prefers the Bedrock agents while the credit stop is clear, one Bedrock builder for each other builder.
Every input is injected (names, the last builder, the credit answer): no clock, no randomness."""
import unittest
from pathlib import Path
from unittest import mock

from tests.test_g0524_guide_proven import plant
from tests.test_panel_approves import Case
from umwayi import goalloop, roleseats

BED = frozenset({"b1", "b2", "b3"})
NAMES = ["n1", "n2", "b1", "n3", "b2", "b3", "n4"]  # the lru order: the Bedrock agents come late, as in run e2e21


class Order(unittest.TestCase):
    def test_the_first_builder_of_a_slice_is_a_bedrock_one_and_the_sides_alternate(self):
        got = roleseats.prefer_bedrock(NAMES, None, BED, True)
        self.assertEqual(got, ["b1", "n1", "b2", "n2", "b3", "n3", "n4"])

    def test_after_a_bedrock_builder_another_kind_is_next_and_the_bedrock_agents_rotate(self):
        got = roleseats.prefer_bedrock(NAMES, "b1", BED, True)
        self.assertEqual(got, ["n1", "b2", "n2", "b3", "n3", "b1", "n4"])
        self.assertEqual(roleseats.prefer_bedrock(NAMES, "b3", BED, True)[:2], ["n1", "b1"])

    def test_after_another_kind_a_bedrock_builder_is_next(self):
        self.assertEqual(roleseats.prefer_bedrock(NAMES, "n2", BED, True)[0], "b1")

    def test_the_same_record_gives_the_same_order(self):
        self.assertEqual(roleseats.prefer_bedrock(NAMES, "n1", BED, True), roleseats.prefer_bedrock(list(NAMES), "n1", set(BED), True))

    def test_a_clear_stop_off_leaves_the_order_as_it_is(self):
        self.assertEqual(roleseats.prefer_bedrock(NAMES, None, BED, False), NAMES)

    def test_no_bedrock_agent_or_only_bedrock_agents_changes_nothing(self):
        self.assertEqual(roleseats.prefer_bedrock(["n1", "n2"], None, BED, True), ["n1", "n2"])
        self.assertEqual(roleseats.prefer_bedrock(["b1", "b2"], None, BED, True), ["b1", "b2"])

    def test_the_input_list_is_not_changed(self):
        names = list(NAMES)
        roleseats.prefer_bedrock(names, None, BED, True)
        self.assertEqual(names, NAMES)


class Marked(Case):
    def setUp(self):
        super().setUp()
        plant(self.root)

    def test_a_marked_out_agent_is_not_in_the_pool_so_it_is_never_preferred(self):
        t = 2_000_000
        roleseats.mark_cooling(self.root, "b1", now=t)
        pool = roleseats.pool(self.root, "builder", ["n1", "b1", "b2", "n2"], now=t + 1)
        self.assertEqual(pool, ("n1", "b2", "n2"))
        self.assertEqual(roleseats.prefer_bedrock(pool, None, BED, True), ["b2", "n1", "n2"])

    def test_the_credit_stop_reached_means_no_preference(self):
        (Path(self.root) / "credits.yaml").write_text("version: 1\ncredits:\n  bedrock:\n    total_uu: 12000\n    left_uu: 500\n    read: 2026-12-23\n", encoding="utf-8")
        self.assertFalse(roleseats.bedrock_clear(self.root, today="2026-12-24"))
        (Path(self.root) / "credits.yaml").write_text("version: 1\ncredits:\n  bedrock:\n    total_uu: 12000\n    left_uu: 12000\n    read: 2026-12-23\n", encoding="utf-8")
        self.assertTrue(roleseats.bedrock_clear(self.root, today="2026-12-24"))

    def test_no_credit_reading_means_no_preference(self):
        self.assertFalse(roleseats.bedrock_clear(self.root, today="2026-12-24"))

    def test_the_bedrock_names_are_the_rows_that_spend_the_credits(self):
        agents = [mock.Mock(platform="bedrock"), mock.Mock(platform="bedrock-aider"), mock.Mock(platform="opencode", provider="amazon-bedrock"),
                  mock.Mock(platform="opencode", provider="opencode"), mock.Mock(platform="claude-code", provider=None)]
        for a, n in zip(agents, ("a", "b", "c", "d", "e")):
            a.name = n
        with mock.patch("umwayi.agents.load", return_value=agents):
            self.assertEqual(roleseats.bedrock_names(self.root), {"a", "b", "c"})


class Idle(unittest.TestCase):
    def test_the_idle_line_names_a_plan_when_no_task_is_queued(self):
        self.assertIn("No approved task is queued", goalloop.NONE_QUEUED)
        self.assertTrue(goalloop.NONE_QUEUED.startswith("Loop: no task can start now."))


if __name__ == "__main__":
    unittest.main()
