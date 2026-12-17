"""deploy/snapshot.py (G-0256 T-03): numbered, checked snapshots of a project's home."""
import io
import os
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import snapshot as sn


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.home, self.store, self.back = base / "home", base / "vol", base / "back"
        (self.home / "root" / ".umwayi").mkdir(parents=True)
        (self.home / "root" / "LOGBOOK.md").write_text("entry 1\n")
        (self.home / "root" / ".umwayi" / "run.lock").write_text("")
        os.symlink("LOGBOOK.md", self.home / "root" / "link")
        os.chmod(self.home / "root" / "LOGBOOK.md", 0o600)

    def test_a_saved_home_comes_back_with_its_files_and_modes_and_no_symlink(self):
        self.assertEqual(sn.save(self.home, self.store), 1)
        self.assertEqual(sn.restore(self.store, self.back), 1)
        log = self.back / "root" / "LOGBOOK.md"
        self.assertEqual((log.read_text(), log.stat().st_mode & 0o777), ("entry 1\n", 0o600))
        self.assertFalse(os.path.lexists(self.back / "root" / "link"), "a symlink member is not unpacked (G-0310 point 6)")
        self.assertTrue((self.back / "root" / ".umwayi" / "run.lock").exists())

    def test_restore_takes_away_the_lock_files_a_cut_git_left_and_no_other(self):
        git = self.home / "root" / ".git"
        (git / "refs" / "heads").mkdir(parents=True)
        for name in ("index.lock", "HEAD.lock", "refs/heads/main.lock", "config"):
            (git / name).write_text("x")
        (self.home / "root" / "notes.lock").write_text("a file of the project")
        sn.save(self.home, self.store)
        self.assertEqual(sn.restore(self.store, self.back), 1)
        back = self.back / "root"
        self.assertEqual(sorted(p.name for p in (back / ".git").rglob("*") if p.is_file()), ["config"])
        self.assertTrue((back / "notes.lock").exists())
        self.assertTrue((back / ".umwayi" / "run.lock").exists())  # umwayi's flock files stay

    def test_numbers_go_up_and_only_the_newest_three_are_kept(self):
        for want in (1, 2, 3, 4, 5):
            (self.home / "root" / "LOGBOOK.md").write_text(f"entry {want}\n")
            self.assertEqual(sn.save(self.home, self.store), want)
        self.assertEqual(sn.numbers(self.store), [3, 4, 5])
        self.assertEqual(len(os.listdir(self.store)), 6)
        self.assertEqual(sn.restore(self.store, self.back), 5)
        self.assertEqual((self.back / "root" / "LOGBOOK.md").read_text(), "entry 5\n")

    def test_a_damaged_newest_snapshot_falls_back_to_the_one_before(self):
        sn.save(self.home, self.store)
        (self.home / "root" / "LOGBOOK.md").write_text("entry 2\n")
        sn.save(self.home, self.store)
        with open(self.store / "snap-00000002.tar", "r+b") as f:
            f.seek(600)
            f.write(b"damage")
        self.assertFalse(sn.valid(self.store, 2))
        self.assertEqual(sn.restore(self.store, self.back), 1)
        self.assertEqual((self.back / "root" / "LOGBOOK.md").read_text(), "entry 1\n")

    def test_a_tar_with_no_checksum_or_a_half_written_one_is_never_used(self):
        sn.save(self.home, self.store)
        (self.store / "snap-00000001.tar.sha256").unlink()
        (self.store / "snap-00000009.tar.tmp").write_bytes(b"half")
        self.assertIsNone(sn.restore(self.store, self.back))
        self.assertEqual(sn.numbers(self.store), [1])

    def test_a_save_that_fails_leaves_the_earlier_snapshot_whole(self):
        sn.save(self.home, self.store)
        with mock.patch.object(sn.os, "fsync", side_effect=OSError):
            self.assertIsNone(sn.save(self.home, self.store))
        self.assertEqual(sorted(os.listdir(self.store)), ["snap-00000001.tar", "snap-00000001.tar.sha256"])
        self.assertTrue(sn.valid(self.store, 1))
        self.assertIsNone(sn.save(self.home / "missing", self.store))

    def test_restore_never_writes_over_a_home_that_is_in_use_or_outside_it(self):
        sn.save(self.home, self.store)
        self.back.mkdir()
        (self.back / "kept").write_text("mine")
        self.assertIsNone(sn.restore(self.store, self.back))
        self.assertEqual((self.back / "kept").read_text(), "mine")
        evil = self.store / "snap-00000005.tar"
        with tarfile.open(evil, "w") as t:
            info = tarfile.TarInfo("../outside.txt")
            info.size = 1
            t.addfile(info, io.BytesIO(b"x"))
        (self.store / "snap-00000005.tar.sha256").write_text(sn._sha256(evil) + "\n")
        fresh = Path(self.tmp.name) / "fresh"
        self.assertEqual(sn.restore(self.store, fresh), 1)  # the evil one is skipped
        self.assertFalse((Path(self.tmp.name) / "outside.txt").exists())
        self.assertIsNone(sn.restore(Path(self.tmp.name) / "no-store", Path(self.tmp.name) / "fresh2"))


if __name__ == "__main__":
    unittest.main()
