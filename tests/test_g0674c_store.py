"""G-0674c (e2e31 Q-1342, G6/Q-1350, G7, F6/B14): the session store facts, the measured shard seconds, the role seat line and the cap meter.
Temporary folders and fakes only: no network, no process."""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import sessionstore, snapshot
from umwayi import budget, rolerotation, units

ROOT = Path(__file__).resolve().parent.parent


class StoreFactsTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="umwayi-g0674c-"))
        self.addCleanup(lambda: shutil.rmtree(self.base, ignore_errors=True))
        self.store, self.home = self.base / "vol" / "self", self.base / "home"
        self.store.mkdir(parents=True)
        self.home.mkdir()

    def test_the_store_is_the_sessions_folder_of_the_project_volume(self):
        self.assertEqual(sessionstore.store_path("/vol/self"), Path("/vol/self/sessions"))

    def test_a_missing_folder_counts_zero_and_never_raises(self):
        self.assertEqual(sessionstore.facts(self.store), (str(self.store / "sessions"), 0, 0))

    def test_files_are_counted_and_a_tmp_leftover_is_not(self):
        folder = self.store / "sessions" / "home" / ".codex" / "sessions"
        folder.mkdir(parents=True)
        (folder / "a.json").write_bytes(b"x" * 2048)
        (folder / "b.json").write_bytes(b"x" * 2048)
        (folder / "c.json.tmp").write_bytes(b"x" * 9999)
        self.assertEqual(sessionstore.facts(self.store), (str(self.store / "sessions"), 4, 2))

    def test_restore_says_where_the_store_is_after_the_restored_line(self):
        tree = self.home / snapshot.SESSION_PATHS[0]
        tree.mkdir(parents=True)
        (tree / "s.json").write_text("{}")
        sessionstore.save_changed(self.store, self.home, {}, lambda s: None, force=True)
        got = []
        sessionstore.restore(self.store, self.base / "fresh", out=got.append)
        self.assertRegex(got[0], r"^Session store: restored \d+ agents \(\d+ KB\)\.$")
        self.assertEqual(got[1], sessionstore.LINE_WHERE % sessionstore.facts(self.store))
        self.assertIn(str(self.store / "sessions"), got[1])

    def test_a_store_with_nothing_to_restore_says_nothing(self):
        got = []
        self.assertEqual(sessionstore.restore(self.store, self.home, out=got.append), 0)
        self.assertEqual(got, [])


class ShardSecondsTests(unittest.TestCase):
    def test_the_early_g066_files_carry_measured_seconds_not_the_guess(self):
        files = json.loads((ROOT / "tools" / "ci_shards.json").read_text())["files"]
        early = [f for f in files if re.search(r"tests/test_g066(0|1|2|3|4|5|6a|6b|6c|6d|7)_", f)]
        self.assertGreaterEqual(len(early), 10)
        for f in early:
            self.assertNotEqual(files[f]["seconds"], 7.0, f)


class RoleLineTests(unittest.TestCase):
    def test_the_line_names_each_role_with_its_helpers_most_seats_first(self):
        table = {"builder": {"codex": 1, "opencode": 3}, "tester": {"vibe": 1}, "guide": {}}
        with mock.patch.object(rolerotation, "used_today", lambda root, kind, day=None: table[kind]):
            self.assertEqual(rolerotation.use_line("r"), "Role seats drawn today: builder opencode 3, codex 1; tester vibe 1")


class CapMeterTests(unittest.TestCase):
    def test_a_declared_estimate_does_not_move_the_metered_figure(self):
        m = units.MICROS_PER_UU
        led = budget.Ledger()
        led.reserves = {"a" * 16: budget.Reserve("a" * 16, "x", "p", 100 * m, "2026-12-25"),
                        "b" * 16: budget.Reserve("b" * 16, "x", "p", 100 * m, "2026-12-25")}
        led.settles = {"a" * 16: budget.Settle("a" * 16, "x", "p", "measured", 5 * m, (), (0, 0, 0, 0), 1, 0),
                       "b" * 16: budget.Settle("b" * 16, "x", "p", "declared", 9000 * m, (), (0, 0, 0, 0), 1, 0)}
        got = budget.metered(led, "2026-12-25")
        self.assertEqual((got["measured"], got["declared"], got["metered"]), (5, 9000, 5))
        self.assertGreater(got["spent"], 9000)
        words = budget.cap_split_words(got, 300)
        self.assertIn("measured 5, declared 9000", words)
        self.assertIn("the cap of 300 UU counts measured, unknown and in flight work, 5 UU", words)


if __name__ == "__main__":
    unittest.main()
