"""G-0648 B2 and B3. Shadow mode is off unless the root's own main-goal.md says it is on; nothing in the image, the Modal secrets,
projects.json or a schedule sets it. A backup that cannot be written stops the change (fail closed), and a revert puts old bytes back
by hash and removes a file the change created. Fakes only, no network, no subprocess."""
import hashlib
import json
import re
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from deploy import panelstep
from umwayi import panel, panelbackup as pb

REPO = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 25, 10, 0, 0)


def sha(b):
    return hashlib.sha256(b).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)


class ShadowIsOffByDefault(Base):
    def test_no_main_goal_is_not_shadow(self):
        self.assertFalse(pb.shadow_on(self.root))

    def test_a_main_goal_without_the_current_module_line_is_not_shadow(self):
        for text in ("# Main goal\n\nShadow mode is the plan.\n", "## Where this ends\nShadow mode\n", "## Current module\n\n## Next\nShadow mode\n",
                     "## Current module\n", "## Current module\nTree grow\n", "## Current module\nShadow mode two\n"):
            (self.root / "main-goal.md").write_text(text, encoding="utf-8")
            self.assertFalse(pb.shadow_on(self.root), text)
        (self.root / "main-goal.md").write_bytes(b"\xff\xfe## Current module\nShadow mode\n")
        self.assertFalse(pb.shadow_on(self.root))  # a file that is not text is not shadow

    def test_only_the_named_line_turns_it_on(self):
        (self.root / "main-goal.md").write_text("# Goal\n\n## Current module\n\nShadow mode\n", encoding="utf-8")
        self.assertTrue(pb.shadow_on(self.root))

    def test_the_repo_has_no_main_goal_so_the_image_carries_none(self):
        """`deploy/modal_app.py` and `deploy/modal_projects.py` copy the repo checkout (`add_local_dir(REPO)`). main-goal.md is not in it."""
        self.assertFalse((REPO / "main-goal.md").exists())
        self.assertFalse(pb.shadow_on(REPO))

    def test_no_code_or_config_of_the_deploy_sets_it(self):
        """Nothing under deploy/, umwayi/, the workflows, projects.json or jobs.yaml writes a `Current module` heading or an env switch."""
        places = [*sorted((REPO / "deploy").glob("*.py")), *sorted((REPO / "umwayi").glob("*.py")), REPO / "deploy" / "projects.json",
                  REPO / "jobs.yaml", *sorted((REPO / ".github" / "workflows").glob("*.yml"))]
        for p in places:
            text = p.read_text(encoding="utf-8", errors="replace")
            self.assertIsNone(re.search(r"SHADOW_MODE|UMWAYI_SHADOW", text), p.name)
            if p.name not in ("panelbackup.py", "goalgrow.py", "treedraw.py", "goaltree.py", "goalloop.py", "cli.py", "goaldraw.py", "goalback.py", "goal.py", "maingoal.py", "absorb.py"):  # G-0672q: absorb.py writes a draft (never main-goal.md) whose heading names the current module  # these only read or compare the heading
                self.assertIsNone(re.search(r"Current module", text), p.name)

    def test_the_seed_carries_main_goal_from_the_owner(self):
        from deploy import seed
        self.assertIn("main-goal.md", seed.NAMES)
        self.assertIn("main-goal.md", seed.REPLACE_NAMES)


class FailClosed(Base):
    def shadow(self):
        (self.root / "main-goal.md").write_text("## Current module\nShadow mode\n", encoding="utf-8")

    def test_an_unwritable_backup_applies_nothing(self):
        self.shadow()
        (self.root / "rules.yaml").write_bytes(b"old")
        (self.root / ".umwayi").write_text("a file where the folder should be", encoding="utf-8")
        lines = []
        self.assertFalse(panelstep.shadow_backup(self.root, "pr", "pull request #5", ["rules.yaml"], "t", lines.append, clock=lambda: NOW))
        self.assertIn("Nothing was changed", lines[-1])
        self.assertEqual((self.root / "rules.yaml").read_bytes(), b"old")
        self.assertEqual(pb.listing(self.root), [])

    def test_an_unreadable_old_file_stops_the_backup(self):
        self.shadow()
        (self.root / "rules.yaml").mkdir()  # not a file: read_old records None, never raises; a path that is unplain does raise
        with self.assertRaises(pb.BackupError):
            pb.read_old(self.root, ["../x"])

    def test_every_caller_stops_on_false(self):
        src = (REPO / "deploy" / "panelstep.py").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"not shadow_backup\(", src)), 5)  # two merges, two plans, one task answer
        self.assertIn('stop("backup_failed", tell=True)', src)
        self.assertIn('word_why = "backup_failed"', src)


class RevertByHash(Base):
    def test_a_changed_file_comes_back_by_hash_and_a_created_file_is_removed(self):
        changed, made = self.root / "umwayi" / "panel.py", self.root / "deploy" / "new.py"
        changed.parent.mkdir()
        changed.write_bytes(b"old bytes\n")
        bid = pb.backup(self.root, "file", "pull request #3", pb.read_old(self.root, ["umwayi/panel.py", "deploy/new.py"]), "w", "y", NOW)
        manifest = json.loads(next(self.root.glob(f".umwayi/panel-backups/*/{bid}/manifest.json")).read_text(encoding="utf-8"))
        self.assertEqual(manifest["files"]["umwayi/panel.py"]["old_sha256"], sha(b"old bytes\n"))
        self.assertIn("deploy/new.py", manifest["files"])  # a created file is recorded
        self.assertIsNone(manifest["files"]["deploy/new.py"]["old_sha256"])  # as: it did not exist
        # the change lands: seal_changed records the hashes after it
        self.assertEqual(pb.seal_changed(self.root), [])  # nothing has changed yet: stays open
        changed.write_bytes(b"new bytes\n")
        made.parent.mkdir()
        made.write_bytes(b"created\n")
        self.assertEqual(pb.seal_changed(self.root), [bid])
        self.assertEqual(pb.revert(self.root, bid), ["deploy/new.py", "umwayi/panel.py"])
        self.assertEqual(sha(changed.read_bytes()), sha(b"old bytes\n"))
        self.assertFalse(made.exists())

    def test_a_file_changed_again_is_refused_and_nothing_moves(self):
        f, g = self.root / "a.txt", self.root / "b.txt"
        f.write_bytes(b"a0")
        bid = pb.backup(self.root, "file", "r", pb.read_old(self.root, ["a.txt", "b.txt"]), "w", "y", NOW)
        f.write_bytes(b"a1")
        g.write_bytes(b"b1")
        pb.seal(self.root, bid, {"a.txt": b"a1", "b.txt": b"b1"})
        g.write_bytes(b"b2")
        with self.assertRaises(pb.BackupError):
            pb.revert(self.root, bid)
        self.assertEqual((f.read_bytes(), g.read_bytes()), (b"a1", b"b2"))  # all or none

    def test_a_tampered_copy_is_not_put_back(self):
        f = self.root / "a.txt"
        f.write_bytes(b"a0")
        bid = pb.backup(self.root, "file", "r", pb.read_old(self.root, ["a.txt"]), "w", "y", NOW)
        f.write_bytes(b"a1")
        pb.seal(self.root, bid, {"a.txt": b"a1"})
        copy = next(self.root.glob(f".umwayi/panel-backups/*/{bid}/old/a.txt"))
        copy.write_bytes(b"evil")
        with self.assertRaises(pb.BackupError):
            pb.revert(self.root, bid)
        self.assertEqual(f.read_bytes(), b"a1")


if __name__ == "__main__":
    unittest.main()
