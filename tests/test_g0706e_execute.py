"""E37-09b / Q-1477 (g0706e, e2e37 10:44:03: two `was refused the call tool_other (tool execute)` lines for one block, and the card did not say
that the OpenCode `execute` tool is refused): the builder card of an OpenCode helper tells it not to use `execute`, and a block that the
fix try ends and benches in the move to failed prints ONE refused line. Fakes only: no helper, no network."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from umwayi import goalrun as gr, goalpacket as gp, rules

RULES = """rules:
  - id: oc-yes-read
    title: read
    text: Allowed.
    verdict: yes
    matchers:
      platform: opencode
      type: tool_read
"""
BLOCK = {"rule": "none", "answer": "Ask me first", "type": "tool_other", "tool": "execute"}


class CardLine(unittest.TestCase):
    def card(self, platform):
        root = Path(tempfile.mkdtemp())
        (root / "rules.yaml").write_text(RULES, encoding="utf-8")
        return gr.rules_card(root, platform)

    def test_the_opencode_card_says_not_to_use_the_execute_tool(self):
        lines = self.card("opencode")
        self.assertIn(gr.EXECUTE_CARD_LINE, lines)
        self.assertIn("`execute`", gr.EXECUTE_CARD_LINE)
        self.assertEqual(lines[0], "Rules in force for opencode (rules.yaml): 0 No, 0 Ask me first, 1 Yes, and 0 general rules for every helper. "
                                   "No beats Ask me first, Ask me first beats Yes, and a call that no rule matches is Ask me first.")  # the owner's words stay

    def test_the_other_platforms_have_no_such_line(self):
        for platform in ("claude-code", "kiro", "muse", "codex"):
            self.assertNotIn(gr.EXECUTE_CARD_LINE, self.card(platform), platform)


class OneBlockLine(unittest.TestCase):
    def fix_stub(self, shadow=True):
        said = []
        stub = NS(goal="G-M0083", task="T-01", said=said, say=said.append, root="r", worktree="w", base="b", blocked=dict(BLOCK),
                  fix_started=True, origin=("failed", "builder"), builder_words=lambda: ("u-oc", "opencode"),
                  unmatched_in_shadow=lambda b: shadow, swap_on_rule_block=lambda b: None, finish=lambda *a, **k: None)
        stub.__dict__["try_done"] = False
        stub.say_blocked_call = lambda b: gr._Run.say_blocked_call(stub, b)
        stub.bench_unmatched_builder = lambda b, counted=False: said.append("BENCH")  # the move to failed says its own full line
        return stub

    def after_block(self, stub):
        res = NS(code=2, reader=NS(saw_timeout=False, saw_budget=False, tail=["x"], err_tail=[], usage=None))
        with mock.patch.object(gr.GIT, "count_ahead", return_value=0), mock.patch.object(gr, "block_recommendation", return_value="text"):
            gr._Run.after_block(stub, res)

    def test_a_fix_try_block_that_the_move_will_bench_prints_no_second_line(self):
        stub = self.fix_stub()
        self.after_block(stub)
        self.assertEqual([l for l in stub.said if "was refused the call" in l], [], stub.said)  # old code: one line here and one in the move

    def test_a_block_that_is_not_benched_in_the_move_still_says_the_call(self):
        stub = self.fix_stub(shadow=False)
        self.after_block(stub)
        self.assertEqual(len([l for l in stub.said if "was refused the call tool_other (tool execute)" in l]), 1, stub.said)

    def test_the_move_to_failed_prints_the_one_line_and_names_execute(self):
        said = []
        stub = NS(root=Path(tempfile.mkdtemp()), goal="G-M0083", task="T-01", say=said.append, env=NS(now=lambda: 5000),
                  builder_words=lambda: ("u-oc", "opencode"))
        gr._Run.bench_unmatched_builder(stub, dict(BLOCK))
        self.assertEqual(len(said), 1)
        self.assertIn("refused the call tool_other (tool execute)", said[0])


if __name__ == "__main__":
    unittest.main()
