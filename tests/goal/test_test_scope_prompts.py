"""G-0031: the owner's test scope rule is stated in the guide's, the builder's and the tester's prompt (umwayi/goalrun.py).

A task runs only its own tests, never a full suite. Each test builds the real prompt and looks for the fixed words, written out
here so that a change of the words in goalrun.py is caught.
"""
import types
import unittest

from umwayi import goalpacket as gp
from umwayi import goalrun as gr

PACKET = types.SimpleNamespace(goal="Do the thing.", checks=("It works.",), files=("umwayi/a.py",), context=())


def flat(text):
    return " ".join(text.split())


class TestScopePromptTests(unittest.TestCase):
    def test_the_planning_prompt_says_a_check_names_only_the_task_s_own_test_files(self):
        text = flat(gr.planning_prompt("Make the thing.", "N"))
        self.assertIn("Each check that runs tests names only the task's own new or changed test files, never a full suite", text)

    def test_the_builder_prompt_says_run_only_the_tests_of_the_code_you_wrote(self):
        text = flat(gr.builder_prompt(PACKET, "G-0001", "T-01", "umwayi/g-0001-t-01", "2026-12-08", "N"))
        self.assertIn("Run only the tests of the code you wrote", text)
        self.assertIn("Never run a full suite.", text)

    def test_the_builder_prompts_say_one_shell_command_at_a_time(self):
        # Q-0315: two builders stopped for the owner on a chained read that a rule refused
        text = flat(gr.builder_prompt(PACKET, "G-0001", "T-01", "umwayi/g-0001-t-01", "2026-12-08", "N"))
        self.assertIn("Run one shell command at a time: no &&, no ;, no | and no other chain or pipe.", text)
        fix = flat(gr.fix_builder_prompt(PACKET, {"try_n": 1}, "G-0001", "T-01", "umwayi/g-0001-t-01", "2026-12-08", "N"))
        self.assertIn(gr.BUILDER_ONE_COMMAND, fix)
        merge = flat(gr.merge_builder_prompt(PACKET, ["umwayi/a.py"], [], "G-0001", "T-01", "umwayi/g-0001-t-01", "N"))
        self.assertIn(gr.BUILDER_ONE_COMMAND, merge)

    def test_the_tester_prompt_says_run_only_the_named_tests_and_never_a_full_suite(self):
        text = flat(gr.tester_prompt(PACKET, "umwayi/g-0001-t-01", "a" * 40, "N", own=gp.own_files("G-0001", "T-01")))
        self.assertIn("Run only the tests that a check names, and never a full suite to answer a check", text)

    def test_the_rule_comes_before_the_nonce_line_in_each_prompt(self):
        prompts = {
            "planning": gr.planning_prompt("Make the thing.", "N"),
            "builder": gr.builder_prompt(PACKET, "G-0001", "T-01", "b", "2026-12-08", "N"),
            "tester": gr.tester_prompt(PACKET, "b", "a" * 40, "N")}
        for role, text in prompts.items():
            with self.subTest(role=role):
                self.assertIn("full suite", text)
                self.assertLess(text.index("full suite"), text.index("Nonce: N"))
                self.assertTrue(text.endswith("Nonce: N\n"))
                self.assertNotIn("—", text)


if __name__ == "__main__":
    unittest.main()
