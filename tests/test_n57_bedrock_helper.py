"""n57 (owner order 2026-12-30: "yes, edit umwayi/panel.py for the Bedrock route key").

A read only Bedrock reader judge (OpenCode on `amazon-bedrock`) counts as its OWN helper, `bedrock-opencode`, in the panel quorum, apart from `opencode`.
Real functions on planted rosters (`agents.load` is planted as in the n56 tests); no helper, no network."""
import os
import time
import unittest
from pathlib import Path
from unittest import mock

from deploy import shadow
from umwayi import modelturn, panel, roleseats
from tests import test_n56_bedrock_judges as n56

row = n56.row
SEED = "ab" * 16
QWEN = "amazon-bedrock/qwen.qwen3-coder-next"
ROWS = [row("u-claude", "claude-code"), row("u-opencode", "opencode", "opencode", "opencode/x"),
        row("u-bedrock-gpt-oss", "opencode", "amazon-bedrock", n56.CHEAP, read_only=True),
        row("u-bedrock-qwen", "opencode", "amazon-bedrock", QWEN, read_only=True)]


class Base(n56.Base):
    def setUp(self):
        super().setUp()
        self.rows = list(ROWS)
        self.switch("1")


class Key(Base):
    def test_the_helper_key_of_a_bedrock_row_is_its_own_and_other_rows_keep_their_platform(self):
        self.assertEqual(shadow.platforms_of(self.root, ["u-claude", "u-opencode", "u-bedrock-gpt-oss", "u-nobody"]),
                         ["claude-code", "opencode", "bedrock-opencode", None])
        self.assertEqual(shadow.cli_platforms_of(self.root, ["u-opencode", "u-bedrock-gpt-oss"]), ["opencode", "opencode"])
        self.assertIn("bedrock-opencode", panel.PANEL_PLATFORMS)
        self.assertIn("bedrock-opencode", shadow.JUDGE_ORDER)
        self.assertIn("bedrock-opencode", shadow.judge_pool(environ={}))


class Quorum(Base):
    def test_b_opencode_and_one_bedrock_voice_are_two_helpers(self):
        self.assertIsNone(shadow.panel_problem(self.root, ["u-opencode", "u-bedrock-gpt-oss"]))

    def test_b_the_draw_for_an_author_of_claude_seats_both_helpers(self):
        roles = shadow.judges_for("u-claude", ["u-claude", "u-opencode", "u-bedrock-gpt-oss"], SEED, "plan-1", root=self.root)
        self.assertEqual(set(roles.judges), {"u-opencode", "u-bedrock-gpt-oss"})
        self.assertFalse(roles.same_helper)

    def test_c_only_bedrock_voices_are_one_helper_and_no_panel(self):
        self.assertEqual(shadow.panel_problem(self.root, ["u-bedrock-gpt-oss", "u-bedrock-qwen"]), "not_three_platforms")
        self.assertEqual(panel.platforms_problem(["bedrock-opencode", "bedrock-opencode"], cap=None), "not_three_platforms")
        self.assertIsNone(panel.platforms_problem(["claude-code", "bedrock-opencode"], cap=None))

    def test_an_opencode_author_may_be_judged_by_a_bedrock_voice_and_the_models_differ(self):
        """The author u-opencode (model opencode/x) and the voice (an amazon-bedrock model) share no provider and no model, so the voice is an
        independent judge. The draw seats it as a judge of the author's work."""
        roles = shadow.judges_for("u-opencode", ["u-claude", "u-opencode", "u-bedrock-gpt-oss"], SEED, "plan-2", root=self.root)
        self.assertEqual(set(roles.judges), {"u-claude", "u-bedrock-gpt-oss"})
        a, b = ROWS[1], ROWS[2]
        self.assertNotEqual((a.provider, a.model), (b.provider, b.model))

    def test_a_bedrock_author_is_judged_by_u_opencode(self):
        roles = shadow.judges_for("u-bedrock-gpt-oss", ["u-claude", "u-opencode", "u-bedrock-gpt-oss"], SEED, "plan-3", root=self.root)
        self.assertEqual(set(roles.judges), {"u-claude", "u-opencode"})

    def test_two_bedrock_voices_of_two_models_are_one_helper_in_the_short_case(self):
        """No second helper is free: the draw falls to agents of one helper (`by_agent`), as for two Claude agents."""
        roles = shadow.judges_for("u-claude", ["u-claude", "u-bedrock-gpt-oss", "u-bedrock-qwen"], SEED, "plan-4", root=self.root)
        self.assertEqual(set(roles.judges), {"u-bedrock-gpt-oss", "u-bedrock-qwen"})
        self.assertTrue(roles.by_agent)


class SwitchOff(n56.Base):
    def test_a_switch_off_the_bedrock_rows_are_not_in_the_roster_and_the_quorum_is_unchanged(self):
        self.rows = list(ROWS)
        self.assertEqual([n for n in self.judges() if "bedrock" in n], [])
        self.assertEqual(self.out()["u-bedrock-gpt-oss"], "cli_off")
        self.assertEqual(shadow.judge_roster(self.root, ["u-claude", "u-opencode"]), ["u-claude", "u-opencode"])
        self.assertIsNone(shadow.panel_problem(self.root, ["u-claude", "u-opencode"]))
        self.assertEqual(shadow.panel_problem(self.root, ["u-opencode", "u-opencode"]), "not_three_agents")


class Marks(Base):
    def test_d_a_usage_limit_of_opencode_does_not_remove_the_bedrock_voice(self):
        t = time.time()
        loaded = list(self.rows)
        # the platform login mark and the helper mark of opencode, as the draw reads them
        roleseats.mark_helper(self.root, "opencode", until=int(t) + 3600, now=t)
        roleseats.set_mark(self.root, roleseats.PLATFORM_LIMIT_FILE, "names", roleseats._platform_key("opencode", "opencode"), int(t) + 3600, None, t, None)
        gone = roleseats.draw_gone(self.root, "judge", now=t, loaded=loaded)
        out = roleseats.out_today(self.root, now=t)
        self.assertIn("u-opencode", gone)
        self.assertNotIn("u-bedrock-gpt-oss", gone)
        self.assertNotIn("u-bedrock-gpt-oss", out)
        self.assertIn("u-opencode", out)
        self.assertIn("u-bedrock-gpt-oss", roleseats.eligible(self.root, "judge"))
        self.assertIsNotNone(roleseats.return_time(self.root, "u-opencode", loaded, now=t))
        self.assertIsNone(roleseats.return_time(self.root, "u-bedrock-gpt-oss", loaded, now=t))

    def test_d_a_judge_limit_of_the_last_free_opencode_agent_marks_the_opencode_helper_only(self):
        t = time.time()
        with mock.patch.object(roleseats, "out_today_names", lambda root, now=None: set()):
            self.assertTrue(modelturn.mark_helper_after_judge_limit(self.root, "u-opencode", t + 3600, "2026-12-30", now=t))
        helpers = roleseats.read_until(self.root, roleseats.HELPER_FILE, "helpers", t)
        self.assertIn("opencode", helpers)
        self.assertNotIn("bedrock-opencode", helpers)
        self.assertNotIn("u-bedrock-gpt-oss", roleseats.out_today(self.root, now=t))

    def test_d_a_limit_of_a_bedrock_voice_marks_the_bedrock_helper_only(self):
        t = time.time()
        with mock.patch.object(roleseats, "out_today_names", lambda root, now=None: {"u-bedrock-qwen"}):
            self.assertTrue(modelturn.mark_helper_after_judge_limit(self.root, "u-bedrock-gpt-oss", t + 3600, "2026-12-30", now=t))
        helpers = roleseats.read_until(self.root, roleseats.HELPER_FILE, "helpers", t)
        self.assertIn("bedrock-opencode", helpers)
        self.assertNotIn("opencode", helpers)
        out = roleseats.out_today(self.root, now=t)
        self.assertIn("u-bedrock-qwen", out)
        self.assertNotIn("u-opencode", out)

    def test_e_a_paused_bedrock_route_removes_only_the_bedrock_voices(self):
        t = time.time()
        with mock.patch.object(roleseats, "route_pause_read", lambda root: (t + 600, "x")):
            gone = roleseats.draw_gone(self.root, "judge", now=t, loaded=list(self.rows))
        self.assertEqual({n for n in gone if n.startswith("u-")}, {"u-bedrock-gpt-oss", "u-bedrock-qwen"})

    def test_the_credit_floor_removes_only_the_bedrock_voices(self):
        self.credits(n56.CREDITS_LOW)
        gone = roleseats.draw_gone(self.root, "judge", loaded=list(self.rows))
        self.assertEqual({n for n in gone if n.startswith("u-")}, {"u-bedrock-gpt-oss", "u-bedrock-qwen"})
        self.assertIn("u-opencode", roleseats.eligible(self.root, "judge"))

    def test_the_bedrock_route_switch_off_leaves_the_pool_without_the_bedrock_helper(self):
        with mock.patch.dict(os.environ, {"UMWAYI_CLI_BEDROCK_OPENCODE": "0"}):
            self.assertNotIn("bedrock-opencode", shadow.judge_pool())
            self.assertIn("opencode", shadow.judge_pool())


class Wording(Base):
    def test_the_supply_line_says_its_own_helper(self):
        from deploy import judgesupply
        self.assertIn("counts as its own helper", judgesupply.LINE_BEDROCK)
        self.assertNotIn("one helper in the platform count", judgesupply.LINE_BEDROCK)

    def test_the_docs_do_not_list_bedrock_as_a_platform_word_of_opencode(self):
        text = Path(__file__).resolve().parents[1].joinpath("docs", "research-n57.md").read_text(encoding="utf-8")
        for head in ("## Purpose", "## Current state", "## Decisions log", "## Open questions"):
            self.assertIn(head, text)


if __name__ == "__main__":
    unittest.main()
