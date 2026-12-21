"""G-0382 (Q-1091): codex keeps its thread state as three files beside its sign in file. A snapshot keeps those files by name and
never the sign in files, the sign in install leaves them alone, and the refresh back step never copies them to the private Volume.

Everything runs on temporary folders with planted fake files. No account, no `modal` and no real CLI exist here."""
from __future__ import annotations

import tarfile
import tempfile
import unittest
from pathlib import Path

from deploy import logins, snapshot

STATE = b"planted fake thread state"
FAKE_LOGIN = b"planted-fake-login-" + b"q" * 12
TOKEN_SHAPED = b"planted-fake-token-" + b"w" * 12
OTHERS = (".codex/auth.json", ".codex/auth.json.lock", ".codex/auth.lock", ".codex/config.toml", ".codex/installation_id",
          ".codex/refresh_token_cache", ".codex/api_key.txt", ".codex/models_cache.json", ".codex/queue_1.sqlite")


def put(base, rel, data=FAKE_LOGIN):
    path = Path(base) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def members(tar_path):
    with tarfile.open(tar_path) as t:
        return {m.name: (t.extractfile(m).read() if m.isfile() else None) for m in t.getmembers()}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home, self.store, self.mount = self.base / "home", self.base / "store", self.base / "mount"
        for folder in (self.home, self.mount):
            folder.mkdir()

    def plant_state(self, home=None):
        for rel in snapshot.STATE_FILES:
            put(home or self.home, rel, STATE)

    def plant_others(self, home=None):
        for rel in OTHERS:
            put(home or self.home, rel, TOKEN_SHAPED)


class AllowlistTests(unittest.TestCase):
    def test_the_list_is_three_state_files_by_name(self):
        self.assertEqual(tuple(r for r in snapshot.STATE_FILES if r.startswith(".codex/")), (".codex/state_5.sqlite", ".codex/state_5.sqlite-wal", ".codex/state_5.sqlite-shm"))  # G-0410: the Hermes database files are kept the same way
        for rel in snapshot.STATE_FILES:
            for word in ("auth", "token", "credential", "key", "lock", "secret"):
                self.assertNotIn(word, rel)

    def test_a_state_file_is_not_a_login_path_and_the_folder_still_is(self):
        for rel in snapshot.STATE_FILES:
            self.assertFalse(snapshot.is_login_path(rel))
            self.assertTrue(snapshot.is_session_path("./" + rel))
        for rel in OTHERS:
            self.assertTrue(snapshot.is_login_path(rel), rel)
        self.assertTrue(snapshot.is_login_path(".codex"))
        self.assertIn(".codex", snapshot.session_parents())
        self.assertEqual(snapshot.session_parents()[0], ".claude")


class SnapshotTests(Base):
    def test_the_state_files_are_in_a_snapshot_and_no_sign_in_file_is(self):
        put(self.home, "root/work.txt", b"work\n")
        self.plant_state()
        self.plant_others()
        n = snapshot.save(self.home, self.store)
        found = members(self.store / ("snap-%08d.tar" % n))
        for rel in snapshot.STATE_FILES:
            self.assertEqual(found["./" + rel], STATE)
        self.assertIn("./.codex", found)
        for rel in OTHERS:
            self.assertNotIn("./" + rel, found)
        self.assertFalse([name for name, data in found.items() if data in (FAKE_LOGIN, TOKEN_SHAPED)])

    def test_no_state_file_means_no_codex_folder_in_the_snapshot(self):
        put(self.home, "root/work.txt", b"work\n")
        self.plant_others()
        n = snapshot.save(self.home, self.store)
        self.assertEqual([name for name in members(self.store / ("snap-%08d.tar" % n)) if ".codex" in name], [])

    def test_a_linked_state_file_is_left_out(self):
        put(self.home, "root/work.txt", b"work\n")
        outside = put(self.base, "outside.db", STATE)
        (self.home / ".codex").mkdir()
        (self.home / ".codex" / "state_5.sqlite").symlink_to(outside)
        n = snapshot.save(self.home, self.store)
        self.assertEqual([name for name in members(self.store / ("snap-%08d.tar" % n)) if "state_5" in name], [])

    def test_restore_brings_the_state_back_and_never_an_old_sign_in(self):
        self.plant_state()
        n = snapshot.save(self.home, self.store)
        tar, sums = snapshot._paths(self.store, n)
        planted = self.base / "planted"
        planted.write_bytes(FAKE_LOGIN)
        with tarfile.open(tar, "a") as t:  # an older snapshot that held a sign in file
            t.add(planted, arcname="./.codex/auth.json")
        sums.write_text(snapshot._sha256(tar) + "\n", encoding="ascii")
        fresh = self.base / "fresh"
        self.assertEqual(snapshot.restore(self.store, fresh), n)
        for rel in snapshot.STATE_FILES:
            self.assertEqual((fresh / rel).read_bytes(), STATE)
        self.assertFalse((fresh / ".codex" / "auth.json").exists())


class SignInOrderTests(Base):
    def setUp(self):
        super().setUp()
        put(self.mount, ".codex/auth.json", b"volume sign in")

    def test_install_after_restore_keeps_the_state_and_adds_only_the_sign_in(self):
        self.plant_state()
        n = snapshot.save(self.home, self.store)
        fresh = self.base / "fresh"
        self.assertEqual(snapshot.restore(self.store, fresh), n)
        report = logins.install(self.mount, fresh)
        self.assertIn("codex", report["present"])
        for rel in snapshot.STATE_FILES:
            self.assertEqual((fresh / rel).read_bytes(), STATE)
        self.assertEqual((fresh / ".codex" / "auth.json").read_bytes(), b"volume sign in")
        self.assertEqual(sorted(p.name for p in (fresh / ".codex").iterdir()),
                         sorted(["auth.json"] + [Path(r).name for r in snapshot.STATE_FILES if r.startswith(".codex/")]))

    def test_install_replaces_a_stale_sign_in_file_and_leaves_the_state(self):
        self.plant_state()
        self.plant_others()
        logins.install(self.mount, self.home)
        for rel in snapshot.STATE_FILES:
            self.assertEqual((self.home / rel).read_bytes(), STATE)
        self.assertEqual((self.home / ".codex" / "auth.json").read_bytes(), b"volume sign in")
        for rel in OTHERS[1:]:
            self.assertFalse((self.home / rel).exists(), rel)

    def test_a_refused_codex_folder_still_leaves_the_state(self):
        self.plant_state()
        outside = put(self.base, "outside", b"x")
        (self.mount / ".codex" / "state_5.sqlite").symlink_to(outside)
        logins.install(self.mount, self.home)
        for rel in snapshot.STATE_FILES:
            self.assertEqual((self.home / rel).read_bytes(), STATE)

    def test_the_slice_order_is_restore_then_install(self):
        text = (Path(__file__).resolve().parent.parent / "deploy" / "container.py").read_text()
        a = text.index('result["restored"] = snapshot.restore(store, project.home)')
        b = text.index("login_store.install(login_base, project.home")
        self.assertLess(a, b)

    def test_refresh_back_never_takes_the_state_to_the_private_volume(self):
        self.plant_state()
        self.plant_others()
        put(self.home, ".codex/auth.json", b"refreshed sign in")
        logins.install(self.mount, self.base / "other")  # a copy that mirrors the Volume at slice start
        changed = logins.collect(self.mount, self.home)
        self.assertEqual(changed, {".codex/auth.json": b"refreshed sign in"})
        logins.write_back(self.mount, changed)
        self.assertEqual(sorted(p.name for p in (self.mount / ".codex").iterdir()), ["auth.json"])
        self.assertEqual((self.mount / ".codex" / "auth.json").read_bytes(), b"refreshed sign in")

    def test_the_state_file_is_never_planned_for_a_copy(self):
        self.plant_state()
        put(self.mount, ".codex/state_5.sqlite", STATE)
        self.assertEqual(logins._plan(str(self.mount), "codex", snapshot.LOGIN_PATHS["codex"]), [".codex/auth.json"])


if __name__ == "__main__":
    unittest.main()
