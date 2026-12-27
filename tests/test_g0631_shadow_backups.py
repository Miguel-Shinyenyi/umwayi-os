"""G-0631: the panel's backups (umwayi/panelbackup.py): write, manifest, revert, refusal, 30 day purge, fail closed, the No rule. Fakes only."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path

from deploy import panelstep
from umwayi import cli, panel, panelbackup as pb, rules

NOW = datetime(2026, 12, 25, 10, 0, 0)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def shadow(self):
        (self.root / "main-goal.md").write_text("# Goal\n\n## Current module\n`Shadow mode`\n", encoding="utf-8")


class BackupTests(Base):
    def test_manifest_and_old_bytes(self):
        bid = pb.backup(self.root, "file", "pull request #3", {"umwayi/panel.py": b"old\n", "new.py": None}, "panel vote", "why", NOW)
        folder = self.root / ".umwayi/panel-backups/2026-12-25" / bid
        m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual((m["id"], m["kind"], m["who"], m["time"]), (bid, "file", "panel vote", "2026-12-25T10:00:00"))
        self.assertEqual(m["revert"], f"python3 -m umwayi panel revert {bid}")
        self.assertEqual((folder / "old/umwayi/panel.py").read_bytes(), b"old\n")
        self.assertIsNone(m["files"]["new.py"]["old_sha256"])

    def test_a_secret_is_never_copied(self):
        bid = pb.backup(self.root, "file", "r", {".env": b"KEY=1", "keys/a.pem": b"x", "serve.token": b"t"}, "w", "y", NOW)
        folder = next(self.root.glob(f".umwayi/panel-backups/*/{bid}"))
        self.assertFalse((folder / "old").exists())
        self.assertEqual(len(json.loads((folder / "manifest.json").read_text())["files"][".env"]["old_sha256"]), 64)
        pb.seal(self.root, bid, {".env": b"KEY=2", "keys/a.pem": b"y", "serve.token": b"u"})
        (self.root / ".env").write_bytes(b"KEY=2")
        with self.assertRaises(pb.BackupError) as e:
            pb.revert(self.root, bid)
        self.assertIn("restore by hand", str(e.exception))

    def test_unwritable_backup_raises_and_bad_paths_are_refused(self):
        for rel in ("/abs", "../x", "a//b", ""):
            with self.assertRaises(pb.BackupError):
                pb.backup(self.root, "file", "r", {rel: b"x"}, "w", "y", NOW)
        (self.root / ".umwayi").write_text("a file, not a folder", encoding="utf-8")
        with self.assertRaises(pb.BackupError):
            pb.backup(self.root, "file", "r", {"a": b"x"}, "w", "y", NOW)

    def test_revert_puts_the_bytes_back_and_refuses_after_a_new_change(self):
        f = self.root / "umwayi" / "panel.py"
        f.parent.mkdir()
        f.write_bytes(b"old")
        bid = pb.backup(self.root, "file", "r", pb.read_old(self.root, ["umwayi/panel.py", "made.txt"]), "w", "y", NOW)
        with self.assertRaises(pb.BackupError):  # not sealed: no record of the state after
            pb.revert(self.root, bid)
        f.write_bytes(b"new")
        (self.root / "made.txt").write_bytes(b"m")
        pb.seal(self.root, bid, {"umwayi/panel.py": b"new", "made.txt": b"m"})
        f.write_bytes(b"changed again")
        with self.assertRaises(pb.BackupError) as e:
            pb.revert(self.root, bid)
        self.assertIn("changed again", str(e.exception))
        self.assertEqual(f.read_bytes(), b"changed again")
        f.write_bytes(b"new")
        self.assertEqual(pb.revert(self.root, bid), ["made.txt", "umwayi/panel.py"])
        self.assertEqual(f.read_bytes(), b"old")
        self.assertFalse((self.root / "made.txt").exists())

    def test_purge_deletes_only_old_folders_inside_the_backup_folder(self):
        old = pb.backup(self.root, "task", "a", {}, "w", "y", NOW - timedelta(days=31))
        fresh = pb.backup(self.root, "task", "b", {}, "w", "y", NOW - timedelta(days=29))
        keep = self.root / "keep.txt"
        keep.write_text("x", encoding="utf-8")
        (self.root / ".umwayi" / "other").mkdir()
        self.assertEqual(pb.purge(self.root, NOW), 1)
        self.assertEqual([r["id"] for r in pb.listing(self.root)], [fresh])
        self.assertNotIn(old, [r["id"] for r in pb.listing(self.root)])
        self.assertTrue(keep.exists() and (self.root / ".umwayi" / "other").exists())
        self.assertEqual(pb.purge(self.root / "none", NOW), 0)

    def test_the_folder_is_git_excluded(self):
        text = (Path(__file__).resolve().parent.parent / ".gitignore").read_text(encoding="utf-8")
        self.assertIn(".umwayi/panel-backups/", text.splitlines())

    def test_cli_lists_and_reverts(self):
        f = self.root / "a.txt"
        f.write_bytes(b"old")
        bid = pb.backup(self.root, "file", "r", pb.read_old(self.root, ["a.txt"]), "w", "y", NOW)
        f.write_bytes(b"new")
        pb.seal(self.root, bid, {"a.txt": b"new"})
        out = StringIO()
        self.assertEqual(cli.main(["--root", str(self.root), "panel", "backups"], out), 0)
        self.assertIn(bid, out.getvalue())
        out = StringIO()
        self.assertEqual(cli.main(["--root", str(self.root), "panel", "revert", bid], out), 0)
        self.assertEqual(f.read_bytes(), b"old")


class ShadowRuleTests(Base):
    def test_shadow_on_reads_the_current_module(self):
        self.assertFalse(pb.shadow_on(self.root))
        self.shadow()
        self.assertTrue(pb.shadow_on(self.root))

    def test_never_list_only_when_shadow_is_off(self):
        for p in ("rules.yaml", "umwayi/panel.py", "deploy/safety.py", ".github/workflows/ci.yml", ".env"):
            self.assertIsNotNone(panel.never_delegated([p]), p)
            if p in ("rules.yaml", ".github/workflows/ci.yml"):  # G-0714b (Q-1626): an owner file needs the owner's Yes row, also in shadow mode
                self.assertEqual(panel.never_delegated([p], shadow=True), "owner_file", p)
                self.assertIsNone(panel.never_delegated([p], shadow=True, approved=(p,)), p)
            else:
                self.assertIsNone(panel.never_delegated([p], shadow=True), p)
        self.assertEqual(panel.never_delegated(["../x"], shadow=True), "path_unclear")
        self.assertEqual(panel.never_delegated(["a.py"], ["budget_raise"], shadow=True), "budget_raise")

    def test_a_no_rule_is_still_no_in_shadow_mode(self):
        self.shadow()
        repo = Path(__file__).resolve().parent.parent
        (self.root / "rules.yaml").write_text((repo / "rules.yaml").read_text(encoding="utf-8"), encoding="utf-8")
        for action, rid in (({"type": "payment"}, "no-money"), ({"type": "git_push", "branch": "main"}, "no-push-main"),
                            ({"type": "x", "amount": 5}, "no-money-amount")):
            d, _ = rules.check_and_log(json.dumps(action), self.root / "rules.yaml", self.root, "2026-12-25")
            self.assertEqual((d.answer, d.rule_id), (rules.NO, rid))
            self.assertFalse(panel.may_answer("ask", {"rule": rid, "answer": "No", "type": action["type"]}, 0, shadow=True))
        self.assertFalse(panel.may_answer("ask", {"rule": "no-publish", "answer": "No", "type": "publish"}, 0, shadow=True))
        self.assertFalse(panel.may_answer("ask", {"rule": "oc-no-guard-edits-filepath", "answer": "No", "type": "tool_write"}, 0, shadow=True))

    def test_panelstep_backs_up_before_a_pr_and_fails_closed(self):
        self.shadow()
        (self.root / "rules.yaml").write_text("old rules", encoding="utf-8")
        lines = []
        self.assertTrue(panelstep.shadow_backup(self.root, "pr", "pull request #9", ["rules.yaml", "docs/a.md"], "t", lines.append, clock=lambda: NOW))
        m = pb.listing(self.root)
        self.assertEqual((len(m), m[0]["files"], m[0]["ref"]), (1, 1, "pull request #9"))  # docs/a.md is not held, so only rules.yaml
        # nothing to save: no backup, still True
        self.assertTrue(panelstep.shadow_backup(self.root, "pr", "pull request #10", ["docs/a.md"], "t", lines.append, clock=lambda: NOW))
        self.assertEqual(len(pb.listing(self.root)), 1)
        # fail closed: the folder cannot be written
        (self.root / ".umwayi" / "panel-backups").rename(self.root / "moved")
        (self.root / ".umwayi" / "panel-backups").write_text("blocked", encoding="utf-8")
        self.assertFalse(panelstep.shadow_backup(self.root, "pr", "pull request #11", ["rules.yaml"], "t", lines.append, clock=lambda: NOW))
        self.assertIn("Nothing was changed", lines[-1])

    def test_shadow_off_means_no_backup_and_no_change(self):
        (self.root / "rules.yaml").write_text("x", encoding="utf-8")
        self.assertTrue(panelstep.shadow_backup(self.root, "pr", "r", ["rules.yaml"], "t", lambda _l: None, clock=lambda: NOW))
        self.assertEqual(pb.listing(self.root), [])


if __name__ == "__main__":
    unittest.main()
