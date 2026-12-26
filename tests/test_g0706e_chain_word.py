"""CHAIN_RULE_WORD (g0706e, auditor cross lane fault 2): the word that names the no-chain rule is written in two places that must not import
each other (`adapters/common/umwayi_gate.py`, which runs inside a helper's hook with no umwayi package, and `umwayi/goalfix.py`). A rule id
that carries the word is a chain refusal in both. This test ties them: if one changes alone, it fails."""
from __future__ import annotations

import unittest

from adapters.common import umwayi_gate
from umwayi import goalfix


class ChainRuleWord(unittest.TestCase):
    def test_the_two_words_are_the_same(self):
        self.assertEqual(umwayi_gate.CHAIN_RULE_WORD, goalfix.CHAIN_RULE_WORD)

    def test_the_word_is_not_empty_and_is_a_plain_rule_id_part(self):
        self.assertRegex(goalfix.CHAIN_RULE_WORD, r"^[a-z][a-z0-9-]{1,30}$")

    def test_a_rule_id_with_the_word_is_a_chain_block_for_the_fix_try_reader(self):
        block = {"rule": "oc-build-" + umwayi_gate.CHAIN_RULE_WORD, "answer": "No"}
        self.assertTrue(goalfix.is_chain_block(block))
        self.assertFalse(goalfix.is_chain_block({"rule": "oc-build-" + umwayi_gate.CHAIN_RULE_WORD, "answer": "Ask me first"}))


if __name__ == "__main__":
    unittest.main()
