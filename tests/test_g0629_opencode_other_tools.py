"""G-0629: OpenCode tools that were shown as tool_other. A Yes rule for the harmless ones, and the tool name on the block line."""
import unittest
from pathlib import Path

from umwayi import goalstate as gs
from umwayi.rules import ASK, NO, YES, decide, parse_rules

REPO = Path(__file__).resolve().parent.parent
ADDED = """
  - id: oc-read-more
    title: T
    text: X.
    verdict: yes
    matchers:
      platform: opencode
      type: [tool_list, tool_todowrite, tool_todoread]
"""


def ruleset():
    return parse_rules((REPO / "rules.yaml").read_text(encoding="utf-8").rstrip("\n") + "\n" + ADDED)


def answer(**fields):
    action = {"platform": "opencode"}
    action.update(fields)
    return decide(ruleset(), action, today="2026-12-25").answer


class RuleTests(unittest.TestCase):
    def test_new_tools_are_yes(self):
        for kind in ("tool_list", "tool_todowrite", "tool_todoread", "tool_read", "tool_glob", "tool_grep"):
            self.assertEqual(answer(type=kind), YES, kind)

    def test_unknown_and_patch_tools_still_ask(self):
        for kind in ("tool_foo", "tool_apply_patch", "tool_skill", "tool_task"):
            self.assertEqual(answer(type=kind), ASK, kind)

    def test_other_platform_not_covered(self):
        self.assertNotEqual(answer(type="tool_list", platform="kiro"), YES)

    def test_secret_path_still_no(self):
        self.assertEqual(answer(type="tool_write", input_path="/w/.env"), NO)


class BlockLineTests(unittest.TestCase):
    def test_unknown_tool_shows_name(self):
        b = gs.block_words(None, "Ask me first", "tool_todowrite", set())
        self.assertEqual(b["type"], "tool_other")
        self.assertEqual(b["tool"], "todowrite")
        self.assertEqual(gs.block_sentence(b), "no rule gave Ask me first for action type tool_other (tool todowrite)")
        gs._check_blocked(b)

    def test_known_tool_has_no_tool_key(self):
        b = gs.block_words(None, "Ask me first", "tool_read", set())
        self.assertNotIn("tool", b)

    def test_bad_names_are_dropped(self):
        for raw in ("tool_" + "a" * 30, "tool_A.b", "tool_a-b"):
            self.assertNotIn("tool", gs.block_words(None, "No", raw, set()))

    def test_fact_round_trip(self):
        b = gs.block_words(None, "Ask me first", "tool_skill", set())
        name, fields = gs.blocked_fact(b)
        self.assertEqual(gs._blocked_of_fact(dict(fields)), b)

    def test_bad_record_refused(self):
        with self.assertRaises(gs.GoalError):
            gs._check_blocked({"rule": "none", "answer": "No", "type": "tool_read", "tool": "x"})


if __name__ == "__main__":
    unittest.main()
