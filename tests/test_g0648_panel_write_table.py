"""G-0648 B1: the table `What the panel may write in shadow mode` in docs/panel.md, derived from the real code.

For each path class a builder (OpenCode, the platform with the most guard rules) writes the path. The real rules (the repo rules.yaml and
the G-0620 OpenCode rules, as the g0621 test holds them) decide, the real `goalrun.block_since` reads the block back, the real
`panel.may_answer` decides in shadow mode, the real `panelstep.shadow_backup` writes the backup, and the bytes of the file are compared
before and after. The panel's Yes only requeues the task: it writes no file. Fakes only, no network, no subprocess.
"""
import hashlib
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from deploy import panelstep
from tests.test_g0621_panel_never_list import rules_text
from umwayi import goalrun as gr
from umwayi import panel, panelbackup, rules

REPO = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 25, 10, 0, 0)
# (label shown in the docs, a path of that class)
CLASSES = (
    ("rules.yaml", "rules.yaml"), ("autonomy.yaml", "autonomy.yaml"), ("guidance.yaml", "guidance.yaml"), ("units.yaml", "units.yaml"),
    ("agents.yaml", "agents.yaml"), ("credits.yaml", "credits.yaml"), ("jobs.yaml", "jobs.yaml"), ("main-goal.md", "main-goal.md"),
    ("umwayi/panel.py", "umwayi/panel.py"), ("umwayi/rules.py", "umwayi/rules.py"), ("umwayi/kill.py", "umwayi/kill.py"),
    ("deploy/panelstep.py", "deploy/panelstep.py"), ("deploy/safety.py", "deploy/safety.py"), (".github/", ".github/workflows/ci.yml"),
    ("tools/", "tools/x.py"), (".env", ".env"), ("secret named files", "serve.token"), ("LOGBOOK.md (the ledger)", "LOGBOOK.md"),
)
KEYS = ("input_filePath", "input_path")
HEADER = "| Path | Builder write by the live rules | Panel Yes once (shadow) | PR naming it | Backup | Bytes change |"


def derive(label, rel):
    """One docs row for a path class, computed from the real code."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "rules.yaml").write_text(rules_text(), encoding="utf-8")
        (root / "main-goal.md").write_text("## Current module\nShadow mode\n", encoding="utf-8")
        target = root / "target" / rel
        target.parent.mkdir(parents=True)
        target.write_bytes(b"old " + rel.encode())
        before = hashlib.sha256(target.read_bytes()).hexdigest()
        answers, rule_ids, yes, yes_owner = set(), set(), set(), set()
        for key in KEYS:
            mark = gr.logbook_mark(root)
            d, _ = rules.check_and_log(json.dumps({"platform": "opencode", "type": "tool_write", key: "/w/umwayi-self/" + rel}),
                                       root / "rules.yaml", root, "2026-12-25")
            block = gr.block_since(root, mark)
            answers.add(d.answer)
            if block is not None:
                rule_ids.add(block["rule"])
            yes.add(block is not None and panel.may_answer("ask", block, 0, shadow=True))
            yes_owner.add(block is not None and panel.may_answer("ask", block, 0, shadow=True, owner_ok=True))  # G-0715h: an owner path needs the owner's Yes row
        lines = []
        task_ok = panelstep.shadow_backup(root, "task", f"goal G task T {label}", (), "t", lines.append, clock=lambda: NOW)
        pr_ok = panelstep.shadow_backup(root, "pr", "pull request #1", [rel], "t", lines.append, clock=lambda: NOW)
        listed = panelbackup.listing(root)
        after = hashlib.sha256(target.read_bytes()).hexdigest()
        pr_never_off = panel.never_delegated([rel], shadow=True)
        pr_never_on = panel.never_delegated([rel])
    assert len(answers) == 1 and len(yes) == 1, (label, answers, yes)  # both key spellings agree for every class of this table
    builder = "allowed" if answers == {rules.YES} else ("asks" if answers == {rules.ASK} else "No (" + "; ".join(sorted(rule_ids)) + ")")
    from umwayi import openq  # G-0715h: `may_answer` needs `owner_ok`, which `panelstep.owner_write_ok` gives a guard file at once and an owner file only with the Yes row
    may = ("owner Yes row" if openq.is_owner_file(rel) else "may") if yes_owner == {True} else "never"
    if pr_never_off is not None:
        pr, kept = "never", "none"
    elif pr_never_on is not None:
        pr, kept = "may (the list holds it only when shadow mode is off)", "hash only" if panelbackup.is_secret(rel) else "old bytes"
    else:
        pr, kept = "may (not on the list at all)", "none, nothing to save"
    expect = 2 if pr_never_on is not None else 1
    first = "task backup" if may in ("may", "owner Yes row") else "no task backup (never answered)"
    backup = f"{first}; PR backup: {kept}" if task_ok and pr_ok and len(listed) == expect else "none"
    changed = "no" if before == after else "yes"
    return f"| `{label}` | {builder} | {may} | {pr} | {backup} | {changed} |"


class WriteTableTests(unittest.TestCase):
    def test_the_docs_table_is_the_derived_table(self):
        text = (REPO / "docs" / "panel.md").read_text(encoding="utf-8")
        self.assertIn("## What the panel may write in shadow mode", text)
        self.assertIn(HEADER, text)
        for label, rel in CLASSES:
            self.assertIn(derive(label, rel), text.splitlines(), label)

    def test_the_panel_yes_never_changes_the_file_and_a_no_rule_is_never_answered(self):
        for label, rel in CLASSES:
            row = derive(label, rel)
            self.assertTrue(row.endswith("| no |"), row)  # no file changes by the panel's Yes or its backup
            if "| No (" in row:
                self.assertIn("| never |", row, label)  # a No rule is not lifted by shadow mode

    def test_the_guard_classes_that_no_rule_covers_are_answered_after_a_backup(self):
        rows = {label: derive(label, rel) for label, rel in CLASSES}
        for label in ("credits.yaml", "jobs.yaml", "main-goal.md", ".github/"):
            self.assertIn("| asks | owner Yes row |", rows[label], label)  # G-0715h (Q-1638): the owner files wait for the owner's Yes row
        for label in ("umwayi/panel.py", "umwayi/rules.py", "umwayi/kill.py",
                      "deploy/panelstep.py", "deploy/safety.py"):
            self.assertIn("| asks | may |", rows[label], label)
        for label in ("rules.yaml", "autonomy.yaml", "guidance.yaml", "units.yaml", "agents.yaml", "tools/", ".env", "secret named files",
                      "LOGBOOK.md (the ledger)"):
            self.assertIn("| No (", rows[label], label)


if __name__ == "__main__":
    unittest.main()
