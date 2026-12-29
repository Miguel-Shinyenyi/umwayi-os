"""N20 (Q-1454): shadow mode and the guard files. The owner changed the meaning on 2026-12-27: the panel may merge a pull request that touches
only guard files (it takes a backup first), and an owner file needs the owner's Yes row. Real functions, scratch roots, no network.
G1 a pull request of only guard files (rules agents units autonomy yaml, .github, main-goal.md, deploy/projects.json are the owner files; the
   guard files are umwayi/panel.py, umwayi/logbook.py, umwayi/amend.py and the tools) is not blocked in shadow mode and gets one backup;
G2 any owner file in the pull request is blocked until its Yes row exists, and a No or an open question is no approval;
G3 outside shadow mode the old list holds."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from deploy import panelstep
from umwayi import openq, panel, panelbackup, taskqueue

TODAY = datetime.now(timezone.utc).strftime("%Y-%m-%d")
GUARD = ["umwayi/panel.py", "umwayi/logbook.py", "umwayi/amend.py", "deploy/safety.py", "tools/x.py"]
OWNER = ["rules.yaml", "agents.yaml", "units.yaml", "autonomy.yaml", ".github/workflows/ci.yml", "main-goal.md", "deploy/projects.json"]


class Case(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="n20g"))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "main-goal.md").write_text("# Goal\n\n## Current module\n`Shadow mode`\n", encoding="utf-8")
        for rel in GUARD + OWNER:
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            if rel != "main-goal.md":
                (self.root / rel).write_text("old", encoding="utf-8")

    def yes(self, path):
        row, _ = openq.file_question(self.root, path, "a", "b", "Q-1234", "e", "w", "o", "r", "keep", [], TODAY, environ={"UMWAYI_RESEARCH": "0"})
        taskqueue.answer(self.root, row.id, "Yes", TODAY, revisit_if="none")
        return row


class GuardOnly(Case):
    def test_g1_guard_files_only_is_not_blocked_and_gets_a_backup(self):
        self.assertTrue(panelbackup.shadow_on(self.root))
        approved = panelstep._approved(self.root)
        self.assertIsNone(panel.never_delegated(GUARD, shadow=True, approved=approved))
        lines = []
        self.assertTrue(panelstep.shadow_backup(self.root, "pr", "pull request #5", GUARD, "merged by the panel vote", lines.append,
                                                clock=lambda: datetime(2026, 12, 29, 10)))
        listed = panelbackup.listing(self.root)
        held = [p for p in GUARD if panel.never_delegated([p])]  # the files the old list holds; logbook.py and amend.py are not on it (seen 2026-12-29)
        self.assertEqual(sorted(held), ["deploy/safety.py", "tools/x.py", "umwayi/panel.py"])
        self.assertEqual((len(listed), listed[0]["files"]), (1, len(held)))
        self.assertTrue(lines and "backup" in lines[0], lines)

    def test_g2_an_owner_file_needs_the_yes_row_and_only_that_file(self):
        for p in OWNER:
            self.assertEqual(panel.never_delegated([p], shadow=True, approved=()), "owner_file", p)
            self.assertEqual(panel.never_delegated(GUARD + [p], shadow=True, approved=()), "owner_file", p + " with guard files")
        self.yes("rules.yaml")
        approved = panelstep._approved(self.root)
        self.assertEqual(approved, ("rules.yaml",))
        self.assertIsNone(panel.never_delegated(GUARD + ["rules.yaml"], shadow=True, approved=approved))
        self.assertEqual(panel.never_delegated(["rules.yaml", "agents.yaml"], shadow=True, approved=approved), "owner_file")

    def test_g2b_a_no_or_an_open_question_is_no_approval(self):
        row, _ = openq.file_question(self.root, "agents.yaml", "a", "b", "Q-1234", "e", "w", "o", "r", "keep", [], TODAY, environ={"UMWAYI_RESEARCH": "0"})
        self.assertEqual(panelstep._approved(self.root), ())
        taskqueue.answer(self.root, row.id, "No", TODAY, revisit_if="none")
        self.assertEqual(panelstep._approved(self.root), ())
        self.assertEqual(panel.never_delegated(["agents.yaml"], shadow=True, approved=panelstep._approved(self.root)), "owner_file")

    def test_g3_outside_shadow_mode_the_old_list_holds(self):
        for p in OWNER:
            self.assertIsNotNone(panel.never_delegated([p]), p)
        self.assertIsNotNone(panel.never_delegated(["umwayi/panel.py"]), "guard files stay on the old list outside shadow mode")


if __name__ == "__main__":
    unittest.main()
