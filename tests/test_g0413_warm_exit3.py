"""G-0413: a warm up turn that the rules answered with Ask me first (exit 3, before any program started) is named `needs_rule`.
Real run: the live rules.yaml listed 12 agent names in `goal-agents-run`, so u-codex, u-vibe and u-agy (and their build agents)
exited 3 in 0.1 s and the line said only `exit_code`."""
import unittest

from umwayi import orient, rules

ASKED = [rules.ASK, "Rule: (none)", "Reason: no rule matches", "Agent u-codex was not started.",
         "Queue item Q-1 asks the owner about this."]


class NeedsRuleTests(unittest.TestCase):
    def test_a_rules_ask_is_its_own_class(self):
        self.assertIn("needs_rule", orient.WARM_CLASSES)
        self.assertEqual(orient.warm_class(3, ASKED), ("needs_rule", "no"))

    def test_the_line_names_the_class_and_the_exit_code(self):
        line = orient.warm_failed_line("u-codex", 3, ASKED, 0.1)
        self.assertIn("class needs_rule", line)
        self.assertIn("exit 3", line)
        self.assertNotIn("Queue item", line)

    def test_other_classes_are_unchanged(self):
        self.assertEqual(orient.warm_class(3, ["Agent a was not started."])[0], "exit_code")
        self.assertEqual(orient.warm_class(1, ["Gate: agent a refused at check login: not signed in. Sign in"])[0], "not_signed_in")
        self.assertEqual(orient.warm_class(None, ASKED)[0], "timeout")
        self.assertEqual(orient.warm_class(2, [])[0], "no_answer")

    def test_a_limit_word_is_still_seen_beside_the_class(self):
        self.assertEqual(orient.warm_class(3, ASKED + ["usage limit reached"])[1], "yes")


if __name__ == "__main__":
    unittest.main()
