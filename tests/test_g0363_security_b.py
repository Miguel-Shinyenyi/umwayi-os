"""G-0363: the guide's security points G-0337 p2 and p3, and the checks that G-0337 p1 and G-0338 p4 are in place. Fakes only."""
from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

from deploy import boot, seed
from tests.test_g0347c_seed_workdir import AGENTS, MAC, put

REPO = Path(__file__).resolve().parent.parent
DOC = (REPO / "docs" / "modal-seed-and-sync.md").read_text(encoding="utf-8")


class RewriteLinesTests(unittest.TestCase):
    """G-0337 p2: one line per workdir rewrite, naming the key and the agent, never the path value."""

    def test_one_line_per_rewrite_without_the_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            store, home = base / "store", base / "home"
            root = home / "root"
            (root / ".git" / "info").mkdir(parents=True)
            put(store, "seed/agents.yaml", AGENTS)
            lines = []
            seed.apply(store, home, None, lambda *a: None, lines.append, "toy")
            seed.place(home, root, lines.append, "toy")
        said = [x for x in lines if "key workdir was rewritten" in x]
        self.assertEqual(len(said), 2)
        self.assertIn("project toy: agents.yaml key workdir was rewritten for agent u-guide.", said)
        self.assertIn("project toy: agents.yaml key workdir was rewritten for agent u-builder.", said)
        self.assertFalse(any(MAC in x or "/Users/" in x for x in lines))
        self.assertIn("seeded", lines[-1])  # the counts line stays last

    def test_an_agent_without_a_name_line_is_named_plainly(self):
        self.assertEqual(seed._agent_of(["agents:\n", f"    workdir: {MAC}\n"], 1), "(unnamed)")


class BootScrubTests(unittest.TestCase):
    """G-0337 p3: the boot failure line scrubs with the scribe filter: email, Bearer word, foreign path, key shaped run."""

    def test_email_and_bearer_and_paths_do_not_reach_the_line(self):
        why = boot._why(ValueError("call failed for me@example.test with Bearer abc at /Users/example/x and /srv/data/y"))
        for bad in ("me@example.test", "Bearer", "/Users/example", "/srv/data"):
            self.assertNotIn(bad, why)
        self.assertIn("call failed for", why)

    def test_a_secret_like_name_and_a_long_run_are_replaced(self):
        why = boot._why(ValueError("password: hunter2 and " + "k" * 24))
        self.assertNotIn("hunter2", why)
        self.assertNotIn("k" * 20, why)

    def test_the_cut_and_the_empty_text_stay(self):
        self.assertEqual(len(boot._why(ValueError("x" + " y" * 300))), boot.WHY_MAX)
        self.assertEqual(boot._why(ValueError("")), "no message")

    def test_it_is_the_scribe_filter(self):
        from umwayi import scribe
        self.assertEqual(boot._why(ValueError("mail me@example.test now")), scribe.scrub_message("mail me@example.test now", boot.WHY_MAX))


class AlreadyDoneTests(unittest.TestCase):
    """G-0337 p1 and G-0338 p4 were built in PR 518 (G-0351): dated copy, one line, and how to undo skip-worktree."""

    def test_the_dated_copy_and_the_line_exist(self):
        self.assertEqual(seed.BACKUP_DIR, ".seed-backup")
        self.assertTrue((REPO / "tests" / "test_g0351b_seed_everything.py").exists())

    def test_the_doc_says_how_to_undo_skip_worktree(self):
        self.assertIn("--no-skip-worktree", DOC)


class DocsTests(unittest.TestCase):
    """G-0337 p4 and G-0334 p1 and p2, by key words."""

    def setUp(self):
        self.deploy = (REPO / "docs" / "modal-deploy.md").read_text(encoding="utf-8")
        self.ui = (REPO / "docs" / "ui-workflow.md").read_text(encoding="utf-8")

    def test_no_doc_pipes_a_vendor_script_into_a_shell(self):
        for rel in ("docs/modal-deploy.md", "docs/ui-workflow.md", "docs/modal-seed-and-sync.md"):
            text = (REPO / rel).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"curl[^\n`|]*https?://[^\n`|]*\|\s*(?:ba)?sh\b", text), rel)
        self.assertIn("downloads the script, reads it", self.deploy)

    def test_the_six_steps_name_the_one_exception(self):
        line = next(x for x in self.deploy.splitlines() if x.startswith("**Going on without the owner"))
        self.assertIn("Q-m6", line)

    def test_a_guide_recommendation_is_not_called_an_owner_decision(self):
        self.assertNotIn("Q-m6 (owner decision", self.deploy)
        self.assertNotIn("(owner, G-0332)", self.deploy)
        self.assertNotIn("decided 2026-12-19, owner", self.ui)
        self.assertIn("owner decision open", self.deploy)
        self.assertIn("owner decision open", self.ui)


if __name__ == "__main__":
    unittest.main()
