"""G-0351 (lane B): a replaced seed file keeps a dated copy of the old one, and one line names the replaced files."""
import tempfile
import unittest
from pathlib import Path

from deploy import seed


def setup(tmp):
    home, root = Path(tmp) / "home", Path(tmp) / "home" / "root"
    (home / seed.STAGE_DIR).mkdir(parents=True)
    root.mkdir(parents=True)
    return home, root


class BackupTests(unittest.TestCase):
    def test_a_different_file_is_kept_dated_and_named_in_one_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            home, root = setup(tmp)
            (root / "units.yaml").write_text("generic\n")
            (home / seed.STAGE_DIR / "units.yaml").write_text("owner\n")
            said = []
            result = seed.place(home, root, said.append, "toy", today="2026-12-19")
            self.assertEqual((root / "units.yaml").read_text(), "owner\n")
            self.assertEqual((home / ".seed-backup" / "2026-12-19" / "units.yaml").read_text(), "generic\n")
            self.assertEqual(result["replaced"], 1)
            named = [ln for ln in said if "the seed replaced" in ln]
            self.assertEqual(len(named), 1)
            self.assertIn("units.yaml", named[0])
            self.assertIn(".seed-backup/2026-12-19/", named[0])

    def test_an_equal_file_needs_no_copy_and_no_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            home, root = setup(tmp)
            (root / "units.yaml").write_text("same\n")
            (home / seed.STAGE_DIR / "units.yaml").write_text("same\n")
            said = []
            seed.place(home, root, said.append, "toy", today="2026-12-19")
            self.assertFalse((home / ".seed-backup").exists())
            self.assertFalse([ln for ln in said if "the seed replaced" in ln])

    def test_a_file_that_is_new_has_nothing_to_keep(self):
        with tempfile.TemporaryDirectory() as tmp:
            home, root = setup(tmp)
            (home / seed.STAGE_DIR / "queue.md").write_text("q\n")
            said = []
            seed.place(home, root, said.append, "toy", today="2026-12-19")
            self.assertFalse((home / ".seed-backup").exists())

    def test_the_backup_is_not_inside_the_root(self):
        self.assertNotIn(seed.BACKUP_DIR, str(Path("root")))
        with tempfile.TemporaryDirectory() as tmp:
            home, root = setup(tmp)
            (root / "rules.yaml").write_text("generic\n")
            (home / seed.STAGE_DIR / "rules.yaml").write_text("owner\n")
            seed.place(home, root, lambda s: None, "toy", today="2026-12-19")
            self.assertFalse(any(seed.BACKUP_DIR in str(p) for p in root.rglob("*")))


if __name__ == "__main__":
    unittest.main()
