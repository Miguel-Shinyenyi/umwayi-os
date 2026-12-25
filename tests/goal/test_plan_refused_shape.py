"""G-M0004 T-01: a plan refused because one task broke a shape rule (a goal or a check that is longer than the limit or is
two sentences, a wrong size or file count) records and shows the task number and the rule, never the plan's text.
Standard library only.
"""

import json
import unittest

from tests.goal import cmdsupport as cs
from umwayi import goal as goalmod
from umwayi import goalpacket as gp
from umwayi import goalstate as gs

TWO_SENTENCES = "Check number two passes. Check number three also passes."
LONG_GOAL = "Do the numbered piece of work " + "and keep going " * 15 + "now."


def line_with(**second):
    line = cs.plan_line(tasks=2)
    line["body"]["tasks"][1].update(second)
    return line


class ParserTests(unittest.TestCase):
    def refused(self, line):
        with self.assertRaises(gp.PlanError) as cm:
            gp.parse_plan(json.dumps(line["body"]).encode("utf-8"), file_size=lambda path: 10)
        return cm.exception

    def test_a_check_of_two_sentences_names_task_2_and_the_checks_rule(self):
        err = self.refused(line_with(checks=[TWO_SENTENCES]))
        self.assertEqual((err.word, err.index), ("checks", 2))
        self.assertIn(err.word, gp.SHAPE_RULES)

    def test_a_check_with_a_line_break_or_a_rules_card_line_is_refused_with_the_checks_word(self):
        # G-0483 B: where a rules line could enter a check. A line break is not printable; the card's lines are refused on one line.
        for check in ("Rules in force for claude-code (rules.yaml): 0 No, 1 Ask me first.\nThe subject of the first check holds",
                      "Rules in force for claude-code: 0 No and 3 general rules",
                      "- No, R-12: the helper never pushes to main",
                      "- and 4 more No rules",
                      "Shell commands that a Yes rule allows here: git status"):
            err = self.refused(line_with(checks=[check]))
            self.assertEqual((err.word, err.index), ("checks", 2), check)
        gp.parse_plan(json.dumps(line_with(checks=["The rules file stays as it is"])["body"]).encode("utf-8"), file_size=lambda path: 10)

    def test_a_goal_over_200_characters_names_its_task_and_the_goal_rule(self):
        self.assertGreater(len(LONG_GOAL), gp.TEXT_MAX)
        err = self.refused(line_with(goal=LONG_GOAL))
        self.assertEqual((err.word, err.index), ("goal", 2))

    def test_every_shape_word_has_a_rule_text_and_no_other_word_does(self):
        self.assertEqual(set(gp.SHAPE_RULES), {"type", "field", "goal", "checks", "files", "prior_art_missing", "prior_art_name",
                                               "prior_art_where", "prior_art_copy", "prior_art_repeated",
                                               "check_module_missing", "no_research"})  # G-0395 added five, G-0611 one, G-0657 one (no_research)
        for text in gp.SHAPE_RULES.values():
            self.assertTrue(text and "—" not in text)


class WordsTests(unittest.TestCase):
    def test_the_words_name_the_task_the_rule_and_its_text(self):
        words = gs.refused_shape_words({"task": 2, "rule": "checks"})
        self.assertEqual(words, f"task 2, rule checks ({gp.SHAPE_RULES['checks']})")

    def test_a_bad_shape_detail_does_not_pass(self):
        for bad in ({"task": 2}, {"task": 0, "rule": "goal"}, {"task": 1000, "rule": "goal"}, {"task": True, "rule": "goal"},
                    {"task": 2, "rule": "nope"}, {"task": 2, "rule": "goal", "text": "x"}, "goal", None):
            with self.subTest(bad=bad):
                with self.assertRaises(gs.GoalError):
                    gs._check_refused_shape(bad)

    def test_the_existing_words_are_unchanged(self):
        g = {"refused": "context", gs.REFUSED_SIZE_KEY: {"task": 2, "total_kb": 251, "limit_kb": 200}}
        self.assertEqual(goalmod._refused_words(g), "context: task 2, 251 KB of context, limit 200 KB")
        g = {"refused": "context", gs.REFUSED_CONTEXT_KEY: {"task": 2, "entry": 1, "why": "missing"}}
        self.assertEqual(goalmod._refused_words(g), "context: task 2, entry 1, missing")
        g = {"refused": "protected", gs.REFUSED_PROTECTED_KEY: {"task": 1, "entry": gp.PROTECTED[0]}}
        self.assertEqual(goalmod._refused_words(g), f"protected: task 1, {gp.PROTECTED[0]}")
        self.assertEqual(goalmod._refused_words({"refused": "unclear"}), "unclear")


class RefusedPlanTests(cs.CmdCase):
    def refuse(self, **second):
        code = self.call("start", cs.GOAL_TEXT, "claude-guide", 20, scripts=[{"steps": [line_with(**second)], "spend": 4}])
        self.assertEqual(code, 2, self.err)
        return gs.list_goals(self.root)[-1]

    def out_of(self, command, goal):
        self.out.clear()
        self.assertEqual(self.call(command, goal), 0)
        return "\n".join(self.out)

    def test_show_names_task_2_and_the_rule_for_a_check_of_two_sentences(self):
        goal = self.refuse(checks=[TWO_SENTENCES])
        g = gs.read_goal(self.root, goal)
        self.assertEqual((g["refused"], g[gs.REFUSED_SHAPE_KEY]), ("checks", {"task": 2, "rule": "checks"}))
        shown = self.out_of("show", goal)
        self.assertIn("task 2", shown)
        self.assertIn("rule checks", shown)
        self.assertNotIn(TWO_SENTENCES, shown + "\n".join(self.err))

    def test_status_names_the_task_and_the_rule_for_a_goal_over_200_characters(self):
        goal = self.refuse(goal=LONG_GOAL)
        status = self.out_of("status", goal)
        self.assertIn("The plan was refused (goal: task 2, rule goal (", status)
        self.assertIn("was refused (goal: task 2, rule goal", "\n".join(self.err))
        self.assertNotIn(LONG_GOAL, status + "\n".join(self.err))

    def test_a_goal_file_with_a_wrong_shape_detail_does_not_read(self):
        goal = self.refuse(checks=[TWO_SENTENCES])
        path = gs.goal_dir(self.root, goal) / "goal.json"
        g = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(dict(g, **{gs.REFUSED_SHAPE_KEY: {"task": 2, "rule": "nope"}})), encoding="utf-8")
        with self.assertRaises(gs.GoalError):
            gs.read_goal(self.root, goal)


if __name__ == "__main__":
    unittest.main()
