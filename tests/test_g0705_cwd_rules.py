"""Q-1456 (G-0401 ask 5): every shipped rule with a `cwd` matcher, and what changed for it now that OpenCode actions carry `cwd` (PR 574).
A differential test: the same OpenCode call with and without `cwd` through the rules. Read only: no rules file is written."""
import unittest
from datetime import date
from pathlib import Path

from adapters.common import umwayi_gate as gate
from umwayi import amend, rules
from umwayi.rules import ASK, YES

REPO = Path(__file__).resolve().parents[1]
WT = "/tmp/umwayi-root-worktrees"


def cwd_rules(rule_list):
    return [r for r in rule_list if any(m.field == "cwd" for m in r.matchers)]


def builder_example():
    """The builder rules of goal.rules.example.yaml (commented out there), with the placeholder worktree root made a real one."""
    lines, on = [], False
    for line in (REPO / "goal.rules.example.yaml").read_text(encoding="utf-8").splitlines():
        if line.startswith("#   - id: builder-no-chain"):
            on = True
            lines = ["rules:"]
        if on and line.startswith("#"):
            lines.append(line[2:] if line.startswith("# ") else "")
    return rules.parse_rules("\n".join(lines).replace("/path/to/umwayi-root-worktrees", WT) + "\n")


def opencode(command, cwd=None):
    return gate.generic_action("opencode", "shell", {"command": command}, cwd)


class TheInventory(unittest.TestCase):
    def test_the_shipped_rules_yaml_has_no_cwd_rule(self):  # the generic copy; the owner's live file is seeded and may differ
        self.assertEqual([r.id for r in cwd_rules(rules.load_rules(REPO / "rules.yaml"))], [])

    def test_the_builder_example_has_five_cwd_rules_all_for_claude_code(self):
        found = cwd_rules(builder_example())
        self.assertEqual([r.id for r in found], ["builder-no-chain", "builder-no-git-output", "builder-write", "builder-shell", "builder-shell-bare"])
        for r in found:
            self.assertIn(("platform", ("claude-code",)), [(m.field, m.values) for m in r.matchers], r.id)


class TheDifferential(unittest.TestCase):
    def test_a_claude_code_builder_rule_does_not_change_for_an_opencode_call(self):
        rl = builder_example()
        for command in ("git status", "git diff x", "ls", "git status && ls"):
            without, with_cwd = rules.decide(rl, opencode(command)), rules.decide(rl, opencode(command, WT + "/g-0001-t-01"))
            self.assertEqual((without.answer, without.rule_id), (with_cwd.answer, with_cwd.rule_id), command)
            self.assertEqual((with_cwd.answer, with_cwd.rule_id), (ASK, None), command)

    def test_the_voted_opencode_rm_rule_is_the_one_that_needs_the_cwd(self):
        yes_id, ids, text = amend.new_rule_blocks("opencode", "tool_shell", "rm", date.today().isoformat(), root=Path("/tmp/umwayi-root"))
        rl = rules.parse_rules("rules:" + text)
        self.assertEqual([r.id for r in cwd_rules(rl)], [yes_id])
        before, after = rules.decide(rl, opencode("rm scratch.txt")), rules.decide(rl, opencode("rm scratch.txt", WT + "/g-0001-t-01"))
        self.assertEqual((before.answer, after.answer, after.rule_id), (ASK, YES, yes_id))
        elsewhere = rules.decide(rl, opencode("rm scratch.txt", "/tmp/other"))
        self.assertEqual(elsewhere.answer, ASK)


if __name__ == "__main__":
    unittest.main()
