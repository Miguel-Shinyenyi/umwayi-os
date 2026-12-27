"""G-M0157 / G-M0406: a refused read-only shell call gets an allowed form that names the Read and Grep tools instead of
an empty string. The chain form and the Ask me first form are unchanged."""
import unittest

from umwayi import goalfix as gf


class ReadOnlyBlockFormTests(unittest.TestCase):
    def test_a_no_tool_bash_block_with_a_non_chain_rule_names_read_and_grep(self):
        b = {"rule": "builder-no-delete", "answer": "No", "type": "tool_bash", "command": "rm -rf x"}
        form = gf.block_form(b)
        self.assertIn("Read tool", form)
        self.assertIn("Grep tool", form)
        self.assertNotEqual(form, "")

    def test_a_no_tool_shell_block_with_a_non_chain_rule_names_read_and_grep(self):
        b = {"rule": "builder-no-delete", "answer": "No", "type": "tool_shell", "command": "rm -rf x"}
        form = gf.block_form(b)
        self.assertIn("Read tool", form)
        self.assertIn("Grep tool", form)
        self.assertNotEqual(form, "")

    def test_a_chain_block_still_returns_the_chain_form(self):
        b = {"rule": "oc-build-no-chain", "answer": "No", "type": "tool_shell", "command": "cd x && ls"}
        form = gf.block_form(b)
        self.assertIn("The call `cd x && ls` was refused because it was chained, piped or redirected.", form)
        self.assertIn("Run one command per call", form)

    def test_an_ask_block_still_returns_ask_form(self):
        b = {"rule": "builder-no-chain", "answer": "Ask me first", "type": "tool_bash"}
        self.assertEqual(gf.block_form(b), gf.ASK_FORM)

    def test_a_non_shell_no_block_still_returns_empty(self):
        b = {"rule": "kiro-no-delete", "answer": "No", "type": "tool_delete_file"}
        self.assertEqual(gf.block_form(b), "")


if __name__ == "__main__":
    unittest.main()
