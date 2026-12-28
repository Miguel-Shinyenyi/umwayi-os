"""G-M0189 T-01: a plan refusal entry accepts the reason words with underscores, such as no_research and
prior_art_missing, so a refused plan can be written to its record. The word pattern is the plain word shape plus the
fixed words of goalpacket.SHAPE_RULES, the same table the plan checker names them from; the writer
(plan_refused_entry) and the reader (the plan_bad fact and the plan_refused shape) share that one pattern.
Standard library only.
"""

import unittest

from tests.goal.goalsupport import GoalCase
from umwayi import goalpacket as gp
from umwayi import goalstate as gs
from umwayi import logbook

D = "2026-12-28"


class WordTests(unittest.TestCase):
    def test_no_research_round_trips(self):
        e = gs.plan_refused_entry(D, "G-0007", "claude-guide", "no_research")
        rec = gs.parse_entry(e)
        self.assertEqual((rec.kind, rec.fields["word"]), ("plan_refused", "no_research"))
        self.assertIn("First problem: no_research.", e.checked)

    def test_prior_art_missing_round_trips(self):
        e = gs.plan_refused_entry(D, "G-0007", "claude-guide", "prior_art_missing")
        rec = gs.parse_entry(e)
        self.assertEqual((rec.kind, rec.fields["word"]), ("plan_refused", "prior_art_missing"))
        self.assertIn("First problem: prior_art_missing.", e.checked)

    def test_every_shape_rule_word_round_trips(self):
        for word in gp.SHAPE_RULES:
            with self.subTest(word=word):
                e = gs.plan_refused_entry(D, "G-0007", "claude-guide", word)
                self.assertEqual(gs.parse_entry(e).fields["word"], word)

    def test_a_word_with_a_space_a_capital_or_a_line_break_is_refused(self):
        for word in ("no research", "No_research", "no_research\nmore", "prior art missing", "Prior_art_missing",
                     "no_research\n"):
            with self.subTest(word=word):
                with self.assertRaises(ValueError, msg=repr(word)):
                    gs.plan_refused_entry(D, "G-0007", "claude-guide", word)

    def test_the_reader_refuses_the_same_bad_words(self):
        good = gs.plan_refused_entry(D, "G-0007", "claude-guide", "no_research")
        for word in ("no research", "No_research", "no_research\nmore"):
            with self.subTest(word=word):
                bad = logbook.Entry(D, "umwayi goal", f"Goal G-0007 plan refused (reason {word}), guide claude-guide",
                                    good.checked, good.not_done)
                with self.assertRaises(gs.EntryError, msg=repr(word)):
                    gs.parse_entry(bad)

    def test_an_underscore_word_that_is_no_plan_refusal_word_is_refused(self):
        # `not_the_goal` is a panel judge code, not a word a plan refusal records (tests/test_g0638_plan_error_text.py
        # pins that it stays refused); only the plain shape and the shape-rule words are accepted.
        with self.assertRaises(ValueError):
            gs.plan_refused_entry(D, "G-0007", "claude-guide", "not_the_goal")


class RecordTests(GoalCase):
    def test_a_plan_refused_as_no_research_is_written_to_its_record(self):
        goal = self.started()
        gs.refuse_plan(self.root, goal, "claude-guide", "no_research", when=self.when, now=self.clock())
        self.assertEqual(gs.read_goal(self.root, goal)["refused"], "no_research")
        self.assertEqual(gs.view(self.root)[goal].refused, "no_research")

    def test_a_plan_refused_as_prior_art_missing_keeps_its_shape_rule(self):
        goal = self.started()
        gs.refuse_plan(self.root, goal, "claude-guide", "prior_art_missing", when=self.when, now=self.clock(),
                       shape={"task": 1, "rule": "prior_art_missing"})
        g = gs.read_goal(self.root, goal)
        self.assertEqual((g["refused"], g[gs.REFUSED_SHAPE_KEY]),
                         ("prior_art_missing", {"task": 1, "rule": "prior_art_missing"}))
        self.assertEqual(gs.view(self.root)[goal].refused, "prior_art_missing")


if __name__ == "__main__":
    unittest.main()
