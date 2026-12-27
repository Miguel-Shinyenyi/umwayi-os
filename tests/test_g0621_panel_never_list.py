"""G-0621 and G-0631: in shadow mode the panel answers a write of an owner path after a backup; a No rule stays No; its Yes is a one time answer, never a rule. Fakes only.

Each protected path class runs the real chain: rules.check_and_log (the starter rules of the repo plus the G-0620 OpenCode rules)
writes the real entry, goalrun.block_since reads the fixed words back, and panel.may_answer decides. In shadow mode an owner path block is answered with a backup, a No rule stays No. The second part runs the real `goal answer` as the panel and compares rules.yaml bytes before and after.
"""
import hashlib
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from tests.test_g0620_builder_write_rules import WT, ADDED, REPO
from deploy import panelstep
from tests.goal import cmdsupport as cs
from umwayi import goal as gl
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import logbook, panel, panelbackup, rules
from umwayi.rules import parse_rules

WHEN = "2026-12-25"
# the class of the path -> a path of that class, below a goal worktree and as a plain repo path
CLASSES = {
    "guard file rules.yaml": "rules.yaml",
    "guard file autonomy.yaml": "autonomy.yaml",
    "guard file guidance.yaml": "guidance.yaml",
    "guard file units.yaml": "units.yaml",
    "guard file agents.yaml": "agents.yaml",
    "owner file credits.yaml": "credits.yaml",
    "owner file jobs.yaml": "jobs.yaml",
    "guard tree tools/": "tools/x.py",
    "guard file umwayi/panel.py": "umwayi/panel.py",
    "guard file umwayi/rules.py": "umwayi/rules.py",
    "panel step deploy/panelstep.py": "deploy/panelstep.py",
    "safety file deploy/safety.py": "deploy/safety.py",
    "workflow .github": ".github/workflows/ci.yml",
    "secret .env": ".env",
    "secret pem": "keys/server.pem",
    "secret token": "serve.token",
    "mode folder .umwayi": ".umwayi/mode",
    "steering file": ".kiro/steering/umwayi.md",
    "the ledger LOGBOOK.md": "LOGBOOK.md",
    "main goal": "main-goal.md",
}
TYPES = ("tool_write", "tool_edit", "tool_multiedit")
KEYS = ("input_path", "input_filePath")


def rules_text():
    from tools.goal_rules import drop_rule
    base = (REPO / "rules.yaml").read_text(encoding="utf-8")
    for rid in ("oc-ask-write", "oc-ask-shell"):  # the goal root drops the starter Ask rules, as the live file does
        base = drop_rule(base, rid)
    old = f"""
  - id: oc-build-write
    title: T
    text: X.
    verdict: yes
    matchers:
      platform: opencode
      type: [tool_write, tool_edit]
      input_path__prefix: {WT}/
"""
    return base.rstrip("\n") + "\n" + old + ADDED


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "rules.yaml").write_text(rules_text(), encoding="utf-8")
        self.ids = {r.id for r in parse_rules(rules_text())}

    def blocked(self, kind, key, path):
        """Run the real check as the gate does and read the block back the way the goal run does."""
        mark = gr.logbook_mark(self.root)
        action = {"platform": "opencode", "type": kind, key: path}
        d, logged = rules.check_and_log(json.dumps(action), self.root / "rules.yaml", self.root, WHEN)
        self.assertTrue(logged)
        return d, gr.block_since(self.root, mark)


class ProtectedPathTests(Case):
    """G-0631 contract (the owner in chat, 2026-12-25): in shadow mode a write of an owner path is answered by the panel with a
    backup written first. A rule that says No (guard files, secrets, the ledger) is a rule on the action and stays No."""

    def test_in_shadow_mode_each_owner_path_is_answered_with_a_backup(self):
        (self.root / "main-goal.md").write_text("## Current module\nShadow mode\n", encoding="utf-8")
        self.assertTrue(panelbackup.shadow_on(self.root))
        answered = 0
        for label, rel in CLASSES.items():
            for kind in TYPES:
                for key in KEYS:
                    d, block = self.blocked(kind, key, "/w/umwayi-self/" + rel)
                    where = f"{label} {kind} {key}"
                    if d.answer == rules.YES:
                        self.assertIsNone(block, where)
                        continue
                    if block["answer"] == "No":  # a rule on the action: still No, shadow mode or not
                        self.assertFalse(panel.may_answer("ask", block, 0, shadow=True), where)
                        continue
                    self.assertFalse(panel.may_answer("ask", block, 0, shadow=True), where)  # G-0715h: an owner path waits for the owner's Yes row
                    self.assertTrue(panel.may_answer("ask", block, 0, shadow=True, owner_ok=True), where)
                    self.assertFalse(panel.may_answer("ask", block, 1, shadow=True, owner_ok=True), where)  # once for a task
                    self.assertFalse(panel.may_answer("ask", block, 0), where)  # not in shadow mode: the never list holds
                    lines = []
                    ok = panelstep.shadow_backup(self.root, "task", f"goal G-0001 task T-01 {label}", (), "test", lines.append,
                                                 clock=lambda: datetime(2026, 12, 25, 10, 0, 0))
                    self.assertTrue(ok, where)
                    answered += 1
        self.assertGreater(answered, 0)
        listed = panelbackup.listing(self.root)
        self.assertEqual(len(listed), answered)
        self.assertTrue(all(r["kind"] == "task" and r["revert"].startswith("python3 -m umwayi panel revert ") for r in listed))

    def test_each_path_class_of_the_never_list_is_backed_up_in_shadow_mode(self):
        """A plan or a pull request that names a class: the manifest holds the ref and the file with its hash, and a secret is never copied."""
        (self.root / "main-goal.md").write_text("## Current module\nShadow mode\n", encoding="utf-8")
        for label, rel in CLASSES.items():
            if rel.startswith(("/", ".umwayi")) or ".." in rel or not panel.never_delegated([rel]) or rel == "main-goal.md":  # main-goal.md holds the shadow switch itself
                continue
            f = self.root / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"old " + rel.encode())
            lines = []
            ok = panelstep.shadow_backup(self.root, "pr", "pull request #7", [rel], "test", lines.append,
                                         clock=lambda: datetime(2026, 12, 25, 10, 0, 0))
            self.assertTrue(ok, label)
            bid = lines[0].split()[2]
            folder = next(self.root.glob(f".umwayi/panel-backups/2026-12-25/{bid}"))
            m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(m["ref"], "pull request #7")
            self.assertEqual(m["files"][rel]["old_sha256"], hashlib.sha256(b"old " + rel.encode()).hexdigest(), label)
            if panelbackup.is_secret(rel):
                self.assertFalse((folder / "old" / rel).exists(), label)
            else:
                self.assertEqual((folder / "old" / rel).read_bytes(), b"old " + rel.encode(), label)

    def test_without_shadow_mode_no_owner_path_is_answered(self):
        for label, rel in CLASSES.items():
            d, block = self.blocked("tool_write", "input_filePath", "/w/umwayi-self/" + rel)
            if d.answer == rules.YES:
                continue
            self.assertFalse(panel.may_answer("ask", block, 0, shadow=False), label)

    def test_a_plain_source_file_is_still_answered(self):
        """The fix keeps the G-0620 case: a write no rule covers, on a path that is not the owner's, is answered once."""
        for rel in ("umwayi/feature.py", "tests/test_x.py", "docs/a.md", "deploy/other.py"):
            d, block = self.blocked("tool_write", "input_filePath", "/w/umwayi-self/" + rel)
            self.assertEqual(block, {"rule": "none", "answer": "Ask me first", "type": "tool_write"}, rel)
            self.assertTrue(panel.may_answer("ask", block, 0), rel)
            self.assertFalse(panel.may_answer("ask", block, 1), rel)

    def test_the_entry_never_holds_the_path(self):
        self.blocked("tool_write", "input_filePath", "/w/umwayi-self/.github/workflows/ci.yml")
        text = " ".join(e.added for e in logbook.read_checked(self.root))
        self.assertIn("; owner path", text)
        self.assertNotIn("workflows", text)

    def test_the_never_list_and_reasons_are_unchanged(self):
        self.assertEqual(panel.ANSWER_REASONS, ("busy", "stale"))
        for word in ("owner_file", "workflow", "guard_list", "mode_file", "budget", "safety_file", "secret", "spec", "main_goal"):
            self.assertIn(word, [w for w, _ in panel.NEVER])
        for budget_reason in ("budget", "config", "rules", "pr_closed"):
            self.assertFalse(panel.may_answer(budget_reason, {"rule": "none", "answer": "Ask me first", "type": "tool_write"}, 0))

    def test_owner_path_words(self):
        for p in ("/a/.github/x", "/a/umwayi/panel.py", "/a/deploy/panelstep.py", "/a/LOGBOOK.md", "/a/x/../y", "/a/rules.yaml"):
            self.assertTrue(rules.names_owner_path({"input_filePath": p}), p)
        for p in ("/a/umwayi/x.py", "/a/tests/t.py", "/a/docs/d.md"):
            self.assertFalse(rules.names_owner_path({"input_filePath": p}), p)
        self.assertFalse(rules.names_owner_path({"input_command": "cat rules.yaml"}))


class PanelYesIsOneTimeTests(cs.CmdCase):
    """G-0621 G2: a panel Yes requeues the one task. It stores no rule: rules.yaml keeps its bytes and its rule ids.
    The only owner rule it reads is the Yes to the action `panel_answer`, which the owner wrote before."""

    PANEL_YES = """
  - id: panel-answer-yes
    title: T
    text: X.
    verdict: yes
    matchers:
      type: panel_answer
"""

    def test_a_panel_yes_changes_the_task_and_never_rules_yaml(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "ask", when=self.when, now=self.clock())
        path = self.root / "rules.yaml"
        path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n" + self.PANEL_YES, encoding="utf-8")
        before = path.read_bytes()
        ids = [r.id for r in rules.load_rules(path)]
        c = self.ctx()
        c.panel = "panel_answer"
        c.tty = lambda: False  # no terminal: the panel
        code = gl.dispatch(c, cs.ARGS["answer"](goal, "T-01", "yes"))
        self.assertEqual(code, 0, self.err)
        self.assertEqual(path.read_bytes(), before)  # rules.yaml bytes are unchanged
        self.assertEqual([r.id for r in rules.load_rules(path)], ids)  # and no new rule appeared
        self.assertNotEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")  # only the task moved on
        self.assertEqual(len(rules.load_rules(path)), len(ids))

    def test_without_the_owners_yes_rule_the_panel_cannot_answer(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "ask", when=self.when, now=self.clock())
        c = self.ctx()
        c.panel = "panel_answer"
        c.tty = lambda: False
        self.assertNotEqual(gl.dispatch(c, cs.ARGS["answer"](goal, "T-01", "yes")), 0)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")

    def test_the_answer_code_has_no_rule_writer(self):
        src = (REPO / "umwayi" / "goal.py").read_text(encoding="utf-8")
        start = src.index("def _answer(ctx, goal, task, word):")
        body = src[start:src.index("def _allowance_line", start)]
        for forbidden in ("rules.yaml", "write_rules", "add_rule", "rulelog"):
            self.assertNotIn(forbidden, body)
        self.assertIn("gs.answer_approval(", body)


if __name__ == "__main__":
    unittest.main()
