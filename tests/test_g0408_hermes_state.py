"""G-0408 (owner evidence 2026-12-21): Hermes needs its provider choice (`config.yaml`), the Nous token store, and its session
store as well as `auth.json`. The slice hand-off copies a whitelist of these from the login folder into the data root of the
image and back, never `.env`, never a link, with caps so the login write back does not refuse the folder. No real Hermes, no
network. Every byte in these tests is a planted word, never a credential."""
from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from deploy import container  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.hermes = self.root / "opt-hermes"
        self.data = self.hermes / "home"
        self.data.mkdir(parents=True)
        self.home = self.root / "home-toy"
        self.login = self.home / ".hermes"
        self.login.mkdir(parents=True)
        self.project = types.SimpleNamespace(id="toy", user="umwayi-toy", home=str(self.home))
        patch = mock.patch.object(container, "HERMES_DIR", str(self.hermes))
        patch.start()
        self.addCleanup(patch.stop)
        self.lines = []

    def out(self, text):
        self.lines.append(text)

    def ok(self, argv, **kw):
        return 0

    def put(self, base, rel, data=b"planted"):
        path = base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path


class PlaceTests(Base):
    def test_sign_in_provider_choice_token_store_and_sessions_land_in_the_data_root_with_private_modes(self):
        for rel in ("auth.json", "config.yaml", "shared/nous_auth.json", "state.db", "sessions/a.jsonl"):
            self.put(self.login, rel, b"planted " + rel.encode())
        self.assertEqual(container.hermes_handoff(self.project, self.ok, self.out), "handed")
        for rel in ("auth.json", "config.yaml", "shared/nous_auth.json", "state.db", "sessions/a.jsonl"):
            target = self.data / rel
            self.assertEqual(target.read_bytes(), b"planted " + rel.encode())
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.lines[0], "project toy: Hermes: 5 state files placed")
        self.assertTrue(all("planted" not in line for line in self.lines))

    def test_the_env_file_and_every_other_file_are_never_copied(self):
        self.put(self.login, ".env", b"planted-key")
        self.put(self.login, "memories/m.md")
        self.put(self.login, "auth.lock")
        container.hermes_handoff(self.project, self.ok, self.out)
        self.assertEqual(sorted(p.name for p in self.data.rglob("*") if p.is_file()), [])
        self.assertEqual(self.lines, ["project toy: Hermes: install handed to umwayi-toy"])

    def test_the_env_file_of_the_data_root_is_never_copied_back(self):
        self.put(self.data, ".env", b"planted-key")
        self.put(self.data, "config.yaml", b"planted provider")
        self.assertTrue(container.hermes_keep(self.project))
        self.assertTrue((self.login / "config.yaml").is_file())
        self.assertFalse((self.login / ".env").exists())

    def test_a_link_in_the_login_folder_is_skipped(self):
        outside = self.root / "outside.txt"
        outside.write_bytes(b"planted outside")
        (self.login / "config.yaml").symlink_to(outside)
        container.hermes_handoff(self.project, self.ok, self.out)
        self.assertFalse((self.data / "config.yaml").exists())

    def test_a_link_in_the_data_root_is_not_followed_on_the_way_back(self):
        outside = self.root / "outside.txt"
        outside.write_bytes(b"planted outside")
        (self.data / "config.yaml").symlink_to(outside)
        self.assertFalse(container.hermes_keep(self.project))
        self.assertFalse((self.login / "config.yaml").exists())

    def test_a_file_over_the_cap_is_left_out(self):
        big = self.put(self.login, "state.db", b"x")
        with big.open("r+b") as handle:
            handle.truncate(container.HERMES_FILE_CAP + 1)
        self.put(self.login, "config.yaml")
        container.hermes_handoff(self.project, self.ok, self.out)
        self.assertFalse((self.data / "state.db").exists())
        self.assertTrue((self.data / "config.yaml").is_file())

    def test_only_the_newest_transcripts_are_placed(self):
        count = container.HERMES_SESSIONS_NEWEST + 5
        for i in range(count):
            path = self.put(self.login, f"sessions/s{i:03d}.jsonl")
            os.utime(path, (1_800_000_000 + i, 1_800_000_000 + i))
        container.hermes_handoff(self.project, self.ok, self.out)
        placed = sorted(p.name for p in (self.data / "sessions").iterdir())
        self.assertEqual(len(placed), container.HERMES_SESSIONS_NEWEST)
        self.assertIn(f"s{count - 1:03d}.jsonl", placed)
        self.assertNotIn("s000.jsonl", placed)


class KeepTests(Base):
    def test_a_changed_session_store_and_config_go_back_and_an_unchanged_one_does_not(self):
        self.put(self.login, "config.yaml", b"planted same")
        self.put(self.data, "config.yaml", b"planted same")
        self.put(self.login, "state.db", b"planted old")
        self.put(self.data, "state.db", b"planted new")
        self.assertTrue(container.hermes_keep(self.project))
        self.assertEqual((self.login / "state.db").read_bytes(), b"planted new")
        self.assertEqual((self.login / "state.db").stat().st_mode & 0o777, 0o600)
        self.assertFalse(container.hermes_keep(self.project))

    def test_transcripts_outside_the_newest_set_are_removed_from_the_login_folder(self):
        for i in range(container.HERMES_SESSIONS_NEWEST + 3):
            path = self.put(self.data, f"sessions/s{i:03d}.jsonl")
            os.utime(path, (1_800_000_000 + i, 1_800_000_000 + i))
        self.put(self.login, "sessions/stale.jsonl")
        container.hermes_keep(self.project)
        names = {p.name for p in (self.login / "sessions").iterdir()}
        self.assertNotIn("stale.jsonl", names)
        self.assertEqual(len(names), container.HERMES_SESSIONS_NEWEST)

    def test_with_no_session_folder_in_the_data_root_the_login_transcripts_stay(self):
        self.put(self.login, "sessions/keep.jsonl")
        self.put(self.data, "config.yaml")
        container.hermes_keep(self.project)
        self.assertTrue((self.login / "sessions" / "keep.jsonl").is_file())

    def test_with_no_login_folder_nothing_is_created(self):
        self.login.rmdir()
        self.put(self.data, "config.yaml")
        self.assertFalse(container.hermes_keep(self.project))
        self.assertFalse(self.login.exists())


if __name__ == "__main__":
    unittest.main()
