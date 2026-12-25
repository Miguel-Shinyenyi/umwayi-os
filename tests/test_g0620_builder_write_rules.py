"""G-0620: the OpenCode filePath write rules, the patch words, and the wider panel answer. Fakes only.

The added rules are held here as text (the owner's live rules.yaml is not in the repo) and run with the repo's own No rules
through the real parser and decide(). When the live file is next to the repo, a test checks that it holds the same ids.
"""
import unittest
from pathlib import Path

from umwayi import goalstate as gs
from umwayi import panel
from umwayi.rules import ASK, NO, YES, decide, parse_rules

REPO = Path(__file__).resolve().parent.parent
WT = "/w/umwayi-self-worktrees"
ADDED = f"""
  - id: oc-build-write-filepath
    title: T
    text: X.
    verdict: yes
    matchers:
      platform: opencode
      type: [tool_write, tool_edit]
      input_filePath__prefix: {WT}/

  - id: oc-no-guard-edits-filepath
    title: T
    text: X.
    verdict: no
    matchers:
      platform: opencode
      type: [tool_write, tool_edit]
      input_filePath__contains: ["rules.yaml", "logbook.md", ".umwayi/", "opencode.json", ".opencode", ".git/", "autonomy.yaml", "guidance.yaml", "units.yaml", "agents.yaml", "tools/"]

  - id: oc-no-secrets-filepath
    title: T
    text: X.
    verdict: no
    matchers:
      platform: opencode
      input_filePath__contains: [".env", ".pem", "id_rsa", ".netrc", "serve.token"]
"""


def ruleset():
    from tools.goal_rules import drop_rule
    base = (REPO / "rules.yaml").read_text(encoding="utf-8")
    for rid in ("oc-ask-write", "oc-ask-shell"):  # the goal root drops the starter Ask rules, as the live file does
        base = drop_rule(base, rid)
    return parse_rules(base.rstrip("\n") + "\n" + ADDED)


def answer(**fields):
    action = {"platform": "opencode", "type": "tool_write"}
    action.update(fields)
    return decide(ruleset(), action, today="2026-12-25").answer


class FilePathRuleTests(unittest.TestCase):
    def test_write_in_worktree_is_yes(self):
        for kind in ("tool_write", "tool_edit"):
            self.assertEqual(answer(type=kind, input_filePath=WT + "/g/a.py"), YES)

    def test_outside_worktree_is_not_yes(self):
        self.assertEqual(answer(input_filePath="/w/other/a.py"), ASK)
        self.assertEqual(answer(input_filePath="/w/umwayi-self-worktrees-x/a.py"), ASK)

    def test_guard_files_stay_no(self):
        for name in ("rules.yaml", "units.yaml", "agents.yaml", ".git/config", "tools/x.py", ".umwayi/a", "opencode.json"):
            self.assertEqual(answer(input_filePath=f"{WT}/g/{name}"), NO, name)

    def test_secrets_stay_no(self):
        self.assertEqual(answer(input_filePath=WT + "/g/.env"), NO)

    def test_chained_shell_is_not_yes(self):
        self.assertNotEqual(decide(ruleset(), {"platform": "opencode", "type": "tool_shell", "input_command": "git status && rm x"},
                                   today="2026-12-25").answer, YES)

    def test_live_file_holds_the_same_ids(self):
        live = REPO.parent / "umwayi-self" / "rules.yaml"
        if not live.exists():
            self.skipTest("no live rules.yaml beside the repo")
        text = live.read_text(encoding="utf-8")
        for rid in ("oc-build-write-filepath", "oc-no-guard-edits-filepath", "oc-no-secrets-filepath"):
            self.assertIn(f"- id: {rid}\n", text)


class BlockWordsTests(unittest.TestCase):
    def test_patch_tools_are_named(self):
        for n in ("apply_patch", "patch", "write_file", "edit_file"):
            self.assertEqual(gs.block_words(None, "Ask me first", "tool_" + n, set())["type"], "tool_" + n)
        self.assertEqual(gs.block_words(None, "Ask me first", "tool_foo", set())["type"], "tool_other")


class PanelWidenTests(unittest.TestCase):
    NONE_WRITE = {"rule": "none", "answer": "Ask me first", "type": "tool_write"}

    def test_unclear_second_wait_needs_unanimous(self):
        self.assertTrue(panel.may_answer("unclear", None, 0, False, True))
        self.assertFalse(panel.may_answer("unclear", None, 1, False, True))
        self.assertTrue(panel.may_answer("unclear", None, 1, False, True, unanimous=True))
        self.assertFalse(panel.may_answer("unclear", None, 1, False, False, unanimous=True))

    def test_no_rule_write_once(self):
        self.assertTrue(panel.may_answer("ask", self.NONE_WRITE, 0))
        self.assertFalse(panel.may_answer("ask", self.NONE_WRITE, 1))

    def test_a_named_rule_or_other_type_stays_with_the_owner(self):
        self.assertFalse(panel.may_answer("ask", {"rule": "oc-no-guard-edits", "answer": "No", "type": "tool_write"}, 0))
        self.assertFalse(panel.may_answer("ask", {"rule": "none", "answer": "Ask me first", "type": "tool_bash"}, 0))
        self.assertFalse(panel.may_answer("ask", {"rule": "none", "answer": "No", "type": "tool_write"}, 0))
        self.assertFalse(panel.may_answer("ask", None, 0))

    def test_never_reasons_unchanged(self):
        self.assertFalse(panel.may_answer("budget", self.NONE_WRITE, 0))
        self.assertFalse(panel.may_answer("fix_cap", None, 0))


if __name__ == "__main__":
    unittest.main()
