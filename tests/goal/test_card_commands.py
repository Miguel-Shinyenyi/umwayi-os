"""G-0012 finding F1: a tester that was not told which shell commands its rules allow guessed `python` and `grep`, got Ask me first, and
exited 1 without running its checks. The task card now names the shell commands a Yes rule allows (`yes_commands`), and the planning
prompt asks for test commands written as `python3 -m unittest`. Guidance, not enforcement: the gate still decides every call."""
import unittest

from tests.goal import cmdsupport as cs
from umwayi import goalrun as gr

RULES = """rules:
  - id: builder-no-chain
    title: one command only
    text: No chains.
    verdict: no
    matchers:
      platform: claude-code
      type: tool_bash
      command__contains: ["&", ";", "|"]
  - id: builder-shell
    title: five commands
    text: Allowed.
    verdict: yes
    matchers:
      platform: claude-code
      type: tool_bash
      command__startswith: ["git status ", "git diff ", "python3 -m unittest "]
  - id: builder-shell-bare
    title: the same, alone
    text: Allowed.
    verdict: yes
    matchers:
      platform: claude-code
      type: tool_bash
      command: ["git status", "python3 -m unittest"]
  - id: cc-read
    title: reads
    text: Allowed.
    verdict: yes
    matchers:
      platform: claude-code
      type: tool_read
  - id: kiro-shell
    title: a kiro command
    text: Allowed.
    verdict: yes
    matchers:
      platform: kiro
      type: tool_bash
      command__startswith: ["ls "]
"""


class CardCommandsTests(cs.CmdCase):
    def card(self, platform="claude-code", text=RULES):
        (self.root / "rules.yaml").write_text(text, encoding="utf-8")
        return gr.rules_card(self.root, platform)

    def test_the_card_names_the_yes_shell_commands_once_each_in_file_order(self):
        line = self.card()[-1]
        self.assertTrue(line.startswith("Shell commands that a Yes rule allows here"))
        self.assertIn(": git status, git diff, python3 -m unittest. ", line)
        self.assertIn("not with a shell command", line)

    def test_only_this_platform_and_only_shell_yes_rules(self):
        line = self.card()[-1]
        self.assertNotIn("ls", line.split(":", 1)[1].split(".")[0])
        self.assertIn("ls", self.card("kiro")[-1])

    def test_no_yes_shell_rule_means_no_line(self):
        text = RULES.split("  - id: builder-shell\n")[0]
        self.assertFalse(any(l.startswith("Shell commands") for l in self.card(text=text)))

    def test_long_or_unprintable_values_are_not_named_and_the_count_is_capped(self):
        many = ", ".join(f'"cmd{i} "' for i in range(30))
        text = RULES.replace('["git status ", "git diff ", "python3 -m unittest "]', "[" + many + ', "' + "x" * 41 + '"]')
        line = self.card(text=text)[-1]
        self.assertEqual(line.split(": ", 1)[1].split(". ")[0].count(","), gr.CARD_MAX_COMMANDS - 1)
        self.assertNotIn("x" * 41, line)

    def test_the_planning_prompt_asks_for_python3(self):
        text = gr.planning_prompt("Build a thing.", "n0nce")
        self.assertIn("python3 -m unittest", text)
        self.assertIn("never python)", text)


if __name__ == "__main__":
    unittest.main()
