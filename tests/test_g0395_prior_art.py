"""G-0395 (Q-1147, owner 2026-12-21): every plan names, per task, an existing efficient system to copy from, and code
refuses a plan that does not. Standard library only."""
import json
import os
import types
import unittest
from unittest import mock

from umwayi import goalpacket as gp
from umwayi import goalrun
from umwayi import goalstate as gs

GOOD = "Linux CFS -- umwayi/goal.py -- keep a fair queue of runnable work"


def plan(*lines):
    base = {"goal": "Add the thing the owner asked for in one sentence.", "context": [], "checks": ["A test of the new thing passes."],
            "size": 30, "files": ["umwayi/goal.py"]}
    tasks = []
    for line in lines:
        t = dict(base)
        if line is not None:
            t["prior_art"] = line
        tasks.append(t)
    return json.dumps({"tasks": tasks}).encode("utf-8")


def problem(*lines, exists=lambda p: p == "umwayi/goal.py"):
    return gp.prior_art_problem(plan(*lines), exists)


class RuleTests(unittest.TestCase):
    def test_a_valid_line_passes(self):
        self.assertIsNone(problem(GOOD))

    def test_a_https_address_with_a_dot_passes(self):
        self.assertIsNone(problem("Git -- https://git-scm.com/docs/git-worktree -- one folder per helper so runs never share"))

    def test_a_missing_line_is_prior_art_missing_and_names_the_task(self):
        err = problem(GOOD, None)
        self.assertEqual((err.word, err.index), ("prior_art_missing", 2))

    def test_a_line_of_two_parts_is_missing(self):
        self.assertEqual(problem("Linux CFS -- umwayi/goal.py").word, "prior_art_missing")

    def test_names_that_say_nothing_are_refused(self):
        for name in ("none", "N/A", "nothing", "TBD", "New", "unknown", "x"):
            self.assertEqual(problem(f"{name} -- umwayi/goal.py -- keep a fair queue of work").word, "prior_art_name", name)

    def test_a_name_over_80_characters_is_refused(self):
        self.assertEqual(problem("A" * 81 + " -- umwayi/goal.py -- keep a fair queue of work").word, "prior_art_name")

    def test_a_path_that_does_not_exist_is_refused(self):
        self.assertEqual(problem("Linux CFS -- umwayi/nothing.py -- keep a fair queue of work").word, "prior_art_where")

    def test_a_url_without_a_dot_or_not_https_is_refused(self):
        for where in ("https://localhost/x", "http://git-scm.com/x", "ftp://git-scm.com"):
            self.assertEqual(problem(f"Git -- {where} -- keep a fair queue of work").word, "prior_art_where", where)

    def test_a_path_with_dots_is_not_a_path(self):
        self.assertEqual(problem("Linux CFS -- ../umwayi/goal.py -- keep a fair queue of work", exists=lambda p: True).word,
                         "prior_art_where")

    def test_a_copy_part_of_three_words_is_refused(self):
        self.assertEqual(problem("Linux CFS -- umwayi/goal.py -- keep a queue").word, "prior_art_copy")

    def test_two_tasks_with_the_same_line_are_refused(self):
        err = problem(GOOD, GOOD)
        self.assertEqual((err.word, err.index), ("prior_art_repeated", 2))

    def test_different_lines_pass(self):
        self.assertIsNone(problem(GOOD, "Linux CFS -- umwayi/goal.py -- charge each run by what it used"))

    def test_the_error_never_holds_the_line(self):
        err = problem("none -- umwayi/goal.py -- keep a fair queue of work")
        self.assertNotIn("fair queue", str(err))

    def test_every_word_has_a_rule_text_and_a_hint(self):
        for word in ("prior_art_missing", "prior_art_name", "prior_art_where", "prior_art_copy", "prior_art_repeated"):
            self.assertIn(word, gp.SHAPE_RULES)
            self.assertIn(word, goalrun.REFUSAL_HINTS)
            self.assertNotIn("—", gp.SHAPE_RULES[word])

    def test_the_words_state_the_task_and_the_rule(self):
        self.assertEqual(gs.refused_shape_words({"task": 2, "rule": "prior_art_copy"}),
                         f"task 2, rule prior_art_copy ({gp.SHAPE_RULES['prior_art_copy']})")

    def test_a_plan_with_the_key_still_parses_and_one_without_it_still_parses(self):
        self.assertEqual(len(gp.parse_plan(plan(GOOD), file_size=lambda p: 10)), 1)
        self.assertEqual(len(gp.parse_plan(plan(None), file_size=lambda p: 10)), 1)

    def test_the_lines_for_the_log_hold_the_name_and_place_only(self):
        self.assertEqual(gp.prior_art_lines(plan(GOOD)), ["T-01: Linux CFS (umwayi/goal.py)"])


class SwitchTests(unittest.TestCase):
    def test_on_unless_the_environment_says_zero(self):
        self.assertTrue(gp.prior_art_on({}))
        self.assertTrue(gp.prior_art_on({"UMWAYI_PRIOR_ART": "1"}))
        self.assertFalse(gp.prior_art_on({"UMWAYI_PRIOR_ART": "0"}))

    def test_the_tests_turn_it_off_by_default(self):
        self.assertEqual(os.environ.get("UMWAYI_PRIOR_ART"), "0")


class RunTests(unittest.TestCase):
    def fake(self, said):
        return types.SimpleNamespace(goal="G-0001", say=said.append, packets=("p",), path_kind=lambda p: "file" if p == "umwayi/goal.py" else None)

    def test_off_it_asks_nothing(self):
        ns = self.fake([])
        self.assertIsNone(goalrun._PlanRun.prior_art_word(ns, plan(None)))

    def test_on_a_plan_without_the_line_is_refused_with_task_and_rule(self):
        ns, said = self.fake([]), []
        ns = self.fake(said)
        with mock.patch.dict(os.environ, {"UMWAYI_PRIOR_ART": "1"}):
            self.assertEqual(goalrun._PlanRun.prior_art_word(ns, plan(GOOD, None)), "prior_art_missing")
        self.assertEqual(ns.refused_shape, {"task": 2, "rule": "prior_art_missing"})
        self.assertIsNone(ns.packets)
        self.assertEqual(said, [])

    def test_on_a_good_plan_says_each_system_and_place(self):
        said = []
        ns = self.fake(said)
        with mock.patch.dict(os.environ, {"UMWAYI_PRIOR_ART": "1"}):
            self.assertIsNone(goalrun._PlanRun.prior_art_word(ns, plan(GOOD)))
        self.assertEqual(said, ["Goal G-0001: prior art T-01: Linux CFS (umwayi/goal.py)"])

    def test_the_prompt_carries_the_rule_only_when_on(self):
        with mock.patch.dict(os.environ, {"UMWAYI_PRIOR_ART": "1"}):
            on = goalrun.planning_prompt("Do a thing.", "n0nce")
        self.assertIn('"prior_art"', on)
        self.assertIn("NAME -- WHERE -- WHAT TO COPY", on)
        self.assertNotIn("—", on)
        self.assertNotIn('"prior_art"', goalrun.planning_prompt("Do a thing.", "n0nce"))


if __name__ == "__main__":
    unittest.main()
