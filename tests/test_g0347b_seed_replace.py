"""G-0347: a seed staged with the `.again` marker replaces the three whole files of rule A (main-goal.md, agents.yaml,
autonomy.yaml) in the project's root. Every other file is still never overwritten, and a first seed overwrites nothing."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from deploy import seed


def put(base, rel, data):
    path = Path(base) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8")
    return path


class ReplaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.store, self.home, self.root = base / "store", base / "home", base / "root"
        (self.root / ".git" / "info").mkdir(parents=True)
        self.home.mkdir()
        self.lines = []
        for name in ("agents.yaml", "main-goal.md", "autonomy.yaml", "queue.md", "LOGBOOK.md"):
            put(self.store, f"seed/{name}", f"new {name}\n")
            put(self.root, name, f"old {name}\n")

    def run_seed(self, again):
        if again:
            (self.store / "seed" / ".again").write_text("", encoding="utf-8")
        seed.apply(self.store, self.home, None, lambda *a: None, self.lines.append, "toy")
        return seed.place(self.home, self.root, self.lines.append, "toy")

    def text(self, name):
        return (self.root / name).read_text(encoding="utf-8")

    def test_a_first_seed_overwrites_nothing(self):
        got = self.run_seed(again=False)
        self.assertEqual(got, {"placed": 0, "skipped": 5})
        self.assertEqual(self.text("agents.yaml"), "old agents.yaml\n")

    def test_again_replaces_exactly_the_three_whole_files(self):
        got = self.run_seed(again=True)
        self.assertEqual(got, {"placed": 0, "skipped": 2, "replaced": 3})
        for name in seed.REPLACE_NAMES:
            self.assertEqual(self.text(name), f"new {name}\n")
        self.assertEqual(self.text("queue.md"), "old queue.md\n")
        self.assertEqual(self.text("LOGBOOK.md"), "old LOGBOOK.md\n")
        self.assertEqual(sorted(p.name for p in self.root.iterdir() if p.name.endswith(".seed-new")), [])

    def test_the_report_says_how_many_were_replaced(self):
        self.run_seed(again=True)
        self.assertIn("seeded 0 files, replaced 3, skipped 2 that already exist.", self.lines[-1])

    def test_the_replace_asked_once_does_not_carry_to_the_next_seed(self):
        self.run_seed(again=True)
        for name in seed.REPLACE_NAMES:
            put(self.store, f"seed/{name}", f"third {name}\n")
        (self.store / "seed" / ".again").unlink(missing_ok=True)
        (self.store / "seed" / ".applied").unlink(missing_ok=True)
        (self.home / ".seed-pending").unlink(missing_ok=True)  # n59: the first seed's note is gone once its marker was committed
        got = self.run_seed(again=False)
        self.assertNotIn("replaced", got)
        self.assertEqual(self.text("agents.yaml"), "new agents.yaml\n")

    def test_a_link_in_place_of_a_whole_file_is_not_followed(self):
        (self.root / "agents.yaml").unlink()
        outside = put(self.store, "outside.txt", "outside\n")
        (self.root / "agents.yaml").symlink_to(outside)
        got = self.run_seed(again=True)
        self.assertEqual(got["replaced"], 2)
        self.assertEqual(outside.read_text(encoding="utf-8"), "outside\n")
        self.assertTrue((self.root / "agents.yaml").is_symlink())
        self.assertIn("symlink 1", self.lines[-1])


if __name__ == "__main__":
    unittest.main()
