"""G-0642: the session store does not copy back what it just restored or only touched, and its lines carry the time and the project tag. Fakes only."""
from __future__ import annotations

import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from deploy import sessionstore, snapshot


class Base(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.base, ignore_errors=True))
        self.home, self.store = self.base / "home", self.base / "store"
        self.sess = self.home / "root" / ".umwayi" / "sessions"
        self.sess.mkdir(parents=True)
        self.tree = self.home / snapshot.SESSION_PATHS[0]
        self.tree.mkdir(parents=True)
        (self.tree / "one.json").write_text('{"a": 1}')
        (self.tree / "logs").mkdir()
        (self.tree / "logs" / "run.log").write_text("line 1\n")
        (self.sess / "a.json").write_text("{}")
        self.lines, self.seen, self.t = [], {}, [0.0]

    def run_pass(self, force=False, tag=None):
        return sessionstore.save_changed(self.store, self.home, self.seen, self.lines.append, force=force, now=lambda: self.t[0],
                                         tag=tag, clock=lambda: 1766634498)


class RestoreThenSaveTests(Base):
    def test_the_first_pass_after_a_restore_copies_nothing_back(self):
        self.run_pass()  # the store now holds a copy of both units
        fresh = {}
        self.assertGreaterEqual(sessionstore.restore(self.store, self.home, out=self.lines.append, seen=fresh), 1)
        self.seen = fresh
        self.lines.clear()
        self.assertEqual(self.run_pass(), 0)
        self.assertEqual(self.run_pass(force=True), 0, "the slice end copies nothing that did not change")
        self.assertEqual(self.lines, [])

    def test_without_the_primed_record_the_first_pass_copies_everything_again(self):
        """The old behaviour (e2e29: restored 189 MB, then saved 132 changed): an empty record copies all."""
        self.run_pass()
        self.seen = {}
        self.assertEqual(self.run_pass(), 2)


class TouchTests(Base):
    def test_a_folder_whose_files_were_only_touched_is_not_copied(self):
        self.run_pass()
        self.lines.clear()
        later = os.stat(self.tree / "one.json").st_mtime + 100
        os.utime(self.tree / "one.json", (later, later))
        self.assertEqual(self.run_pass(), 0)
        self.assertEqual(self.run_pass(force=True), 0)
        self.assertEqual(self.lines, [])

    def test_a_log_line_alone_is_not_a_change_but_a_real_edit_is(self):
        self.run_pass()
        with open(self.tree / "logs" / "run.log", "a") as f:
            f.write("line 2\n")
        later = os.stat(self.tree / "logs" / "run.log").st_mtime + 100
        os.utime(self.tree / "logs" / "run.log", (later, later))
        os.utime(self.tree, (later, later))
        self.assertEqual(self.run_pass(), 0)
        (self.tree / "one.json").write_text('{"a": 2}')
        self.assertEqual(self.run_pass(), 1)
        self.assertEqual((self.store / sessionstore.STORE / "home" / snapshot.SESSION_PATHS[0] / "one.json").read_text(), '{"a": 2}')

    def test_the_digest_ignores_volatile_names_only(self):
        a = sessionstore.tree_digest(self.tree)
        (self.tree / "x.lock").write_text("1")
        self.assertEqual(sessionstore.tree_digest(self.tree), a)
        (self.tree / "new.json").write_text("1")
        self.assertNotEqual(sessionstore.tree_digest(self.tree), a)


class LineTests(Base):
    def test_lines_carry_the_time_and_the_tag(self):
        self.run_pass(tag="self")
        self.assertEqual(len(self.lines), 1)
        self.assertRegex(self.lines[0], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ \[self\] Session store: 2 unit\(s\) changed, 0 unchanged and skipped, \d+ KB\.$")

    def test_restore_line_is_stamped_too(self):
        self.run_pass()
        got = []
        sessionstore.restore(self.store, self.home, out=got.append, tag="self", clock=lambda: 1766634498)
        self.assertRegex(got[0], r"^\d{4}-.*Z \[self\] Session store: restored \d+ agents \(\d+ KB\)\.$")

    def test_no_tag_keeps_the_bare_line(self):
        self.run_pass()
        self.assertTrue(re.match(r"^Session store: \d+ unit\(s\) changed", self.lines[0]))


if __name__ == "__main__":
    unittest.main()
