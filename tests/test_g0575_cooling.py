"""G-0575: an agent whose builder or guide run just ended with an exit code is not drawn again for COOL_S seconds (no wall clock:
every time is injected). A swap stays a usage limit only, so the mark never reaches `out_today`."""
import unittest
from unittest import mock
from types import SimpleNamespace

from tests.test_g0524_guide_proven import plant
from tests.test_panel_approves import Case
from umwayi import goalrun as gr, roleseats


class Cooling(Case):
    def setUp(self):
        super().setUp()
        plant(self.root)

    def test_mark_and_expiry(self):
        t = 2_000_000
        self.assertTrue(roleseats.mark_cooling(self.root, "u-vibe", now=t))
        self.assertEqual(roleseats.cooling(self.root, t + roleseats.COOL_S - 1), {"u-vibe"})
        self.assertEqual(roleseats.cooling(self.root, t + roleseats.COOL_S + 1), set())
        self.assertFalse(roleseats.mark_cooling(self.root, "Bad Name", now=t))
        self.assertNotIn("u-vibe", roleseats.out_today(self.root, now=t))  # not a usage limit, not a bench

    def test_a_proven_guide_that_ended_with_an_exit_code_cools_off(self):
        t = 2_000_000
        line = roleseats.mark_guide_out(self.root, "claude-guide", roleseats.COOL_WORD, now=t)
        self.assertEqual(line, "Agent claude-guide is not drawn again for 10 minutes: its guide run just ended with an exit code.")
        self.assertEqual(roleseats.cooling(self.root, t + 1), {"claude-guide"})
        self.assertNotIn("claude-guide", roleseats.eligible(self.root, "guide", now=t + 1))
        self.assertNotIn("claude-guide", roleseats.pool(self.root, "guide", ["claude-guide", "u-vibe"], now=t + 1))
        self.assertIn("u-vibe", roleseats.pool(self.root, "guide", ["claude-guide", "u-vibe"], now=t + 1))
        self.assertEqual(roleseats.pool(self.root, "guide", ["claude-guide", "u-vibe"], now=t + roleseats.COOL_S + 1)[0], "claude-guide")

    def test_other_refusal_words_and_limits_do_not_cool_a_proven_guide(self):
        t = 2_000_000
        self.assertIsNone(roleseats.mark_guide_out(self.root, "claude-guide", "unclear", now=t))
        self.assertIsNone(roleseats.mark_guide_out(self.root, "claude-guide", "usagelimit", now=t))
        self.assertEqual(roleseats.cooling(self.root, t), set())

    def test_an_unproven_guide_keeps_the_four_hour_mark(self):
        t = 2_000_000
        self.assertIn("4 hours", roleseats.mark_guide_out(self.root, "u-vibe", roleseats.COOL_WORD, now=t))
        self.assertEqual(roleseats.cooling(self.root, t), set())

    def test_the_tester_draw_ignores_cooling(self):
        t = 2_000_000
        roleseats.mark_cooling(self.root, "u-vibe", now=t)
        self.assertEqual(roleseats.pool(self.root, "tester", ["u-vibe", "u-codex"], now=t + 1), ("u-vibe", "u-codex"))


class FixTry(unittest.TestCase):
    """`_FixRun._pick_rotated_builder` with the file reads replaced: the builder that just ended with an exit code does not take the next try,
    after ONE failed try (the old rule needed two with a refusal cause), and an old mark does not."""

    def pick(self, cooling):
        mk = lambda n, p: SimpleNamespace(name=n, platform=p, writes=True)  # noqa: E731
        agents = [mk("a-build", "claude-code"), mk("b-build", "kiro"), mk("c-build", "opencode")]
        stub = SimpleNamespace(root="/x", goal="G-0001", env=SimpleNamespace(now=lambda: 2_000_000), read_fix_events=lambda: [],
                               g={"builder": "a-build", "tester": "t", "guide": "g"})
        with mock.patch.object(gr.agents, "load", return_value=agents), \
                mock.patch.object(gr.agents, "canonical", side_effect=lambda _a, n: n), \
                mock.patch.object(gr, "_known_builder_names", return_value=["a-build", "b-build", "c-build"]), \
                mock.patch.object(gr, "_goal_judge_names", return_value=[]), \
                mock.patch.object(roleseats, "cooling", return_value=cooling):
            return gr._FixRun._pick_rotated_builder(stub)

    def test_a_cooling_builder_is_replaced(self):
        self.assertEqual(self.pick({"a-build"}), "b-build")

    def test_no_cooling_means_no_rotation(self):
        self.assertIsNone(self.pick(set()))
        self.assertIsNone(self.pick({"c-build"}))  # another agent cooling does not move this task's builder


if __name__ == "__main__":
    unittest.main()
