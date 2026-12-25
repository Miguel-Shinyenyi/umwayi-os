"""G-0666c (e2e31): login copy refusals are named as such, the hermes hash words, the seed counts, the session store numbers and its delete rule.
Fakes and temporary folders only: no network, no process."""
from __future__ import annotations

import os
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import container, imagecmds, logins, seed, sessionstore, snapshot
from tests.test_g0578_signin_marks import AGENTS, Fixture


def put(base, rel, data=b"x"):
    path = Path(base) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class Tmp(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="umwayi-g0666c-"))
        self.addCleanup(lambda: shutil.rmtree(self.base, ignore_errors=True))
        self.mount, self.home = self.base / "mount", self.base / "home"
        self.mount.mkdir()
        self.home.mkdir()


class LoginCopyTests(Tmp):
    def install(self):
        return logins.install(self.mount, self.home, None, lambda *a: None)

    def test_agy_copies_when_a_link_stays_inside_its_folder(self):
        put(self.mount, ".gemini/oauth_creds.json")
        os.symlink(self.mount / ".gemini" / "oauth_creds.json", self.mount / ".gemini" / "alias.json")
        report = self.install()
        self.assertIn("agy", report["present"])
        self.assertTrue((self.home / ".gemini" / "oauth_creds.json").is_file())
        self.assertFalse((self.home / ".gemini" / "alias.json").exists(), "the link itself is never copied")

    def test_a_link_out_of_the_folder_is_still_refused(self):
        outside = put(self.base, "outside/secret")
        put(self.mount, ".gemini/oauth_creds.json")
        os.symlink(outside, self.mount / ".gemini" / "leak")
        report = self.install()
        self.assertEqual(report["reasons"].get("agy"), "symlink")
        self.assertFalse((self.home / ".gemini").exists())
        self.assertEqual(logins.precheck(self.mount), {"agy": "symlink"})

    def test_the_login_path_itself_as_a_link_stays_refused(self):
        outside = put(self.base, "outside/secret")
        os.symlink(outside.parent, self.mount / ".grok")
        self.assertEqual(self.install()["reasons"].get("grok"), "symlink")

    def test_grok_and_agy_get_a_higher_file_count_and_kimi_does_not(self):
        for i in range(logins.MAX_FILES + 5):
            put(self.mount, f".grok/f{i}")
            put(self.mount, f".kimi-code/f{i}")
        report = self.install()
        self.assertIn("grok", report["present"])
        self.assertEqual(report["reasons"].get("kimi"), "too_many")
        self.assertEqual(logins.FILES_CAP[".grok"], 1024)

    def test_over_the_higher_count_grok_is_refused_with_the_word(self):
        for i in range(logins.FILES_CAP[".grok"] + 1):
            put(self.mount, f".grok/f{i}")
        self.assertEqual(logins.precheck(self.mount), {"grok": "too_many"})
        self.assertIn("grok refused (too_many)", logins.line("p", {"refused": ["grok"], "reasons": {"grok": "too_many"}}))


class SignInLineTests(Fixture):
    def test_a_refused_copy_is_a_copy_fault_and_gets_no_mark(self):
        env = {container.REFUSED_ENV: container.refused_word({"codex": "symlink"})}
        marked = self.marks({"codex": False, "opencode": True}, now=1000, environ=env)
        self.assertEqual(marked, [])
        said = "\n".join(self.out)
        self.assertIn("codex login files refused: symlink (a copy fault, not a sign in problem", said)
        self.assertNotIn("codex is not signed in", said)
        self.assertNotIn("Sign-in check: codex not signed in", said)

    def test_the_word_round_trips_and_drops_unknown_reasons(self):
        self.assertEqual(container.refused_word({"agy": "symlink", "grok": "too_many", "x": "bad"}), "agy=symlink,grok=too_many")
        self.assertEqual(container.refused_of({container.REFUSED_ENV: "agy=symlink,grok=nope,=too_many"}), {"agy": "symlink"})
        self.assertEqual(container.refused_word({}), "-")

    def test_no_agents_file_yet_is_not_said_as_a_fault(self):
        def load():
            raise FileNotFoundError("agents.yaml")
        container.signin_marks(self.project, {}, self.out.append, load=load)
        said = "\n".join(self.out)
        self.assertIn("agents file is not placed yet", said)
        self.assertNotIn("could not be read", said)

    def test_hermes_that_is_not_installed_is_said_once_with_the_reason(self):
        agents = AGENTS + [types.SimpleNamespace(name="hermes-a", platform="hermes", provider=None)]
        build = self.base_file("build-info.txt", imagecmds.HERMES_HASH_MARK + ": expected a, real b\n")
        with mock.patch.object(imagecmds, "BUILD_INFO", build):
            container.signin_marks(self.project, {}, self.out.append, load=lambda: agents, absent=("hermes",))
        lines = [x for x in self.out if "hermes" in x]
        self.assertEqual(len(lines), 1)
        self.assertIn("hermes not installed (installer hash changed)", lines[0])

    def base_file(self, name, text):
        path = Path(self.home) / name
        path.write_text(text)
        return str(path)

    def test_the_hermes_absent_line_names_the_hash_when_the_build_said_so(self):
        build = self.base_file("bi.txt", imagecmds.HERMES_HASH_MARK + ": expected a, real b\n")
        with mock.patch.object(imagecmds, "BUILD_INFO", build), mock.patch.object(container, "HERMES_DIR", str(Path(self.home) / "nohermes")):
            out = []
            self.assertEqual(container.hermes_handoff(self.project, lambda *a, **k: 0, out.append), "absent")
        self.assertEqual(out, ["project toy: Hermes: not installed (installer hash changed)"])


class HermesBuildTests(unittest.TestCase):
    def test_the_chain_prints_the_expected_and_the_real_hash_on_a_mismatch_and_fails(self):
        chain = imagecmds._HERMES_CHAIN
        self.assertIn(imagecmds.HERMES_HASH_MARK + ": expected " + imagecmds.HERMES_INSTALLER_SHA256 + ", real $real", chain)
        self.assertLess(chain.index("sha256sum -c -"), chain.index("bash /tmp/hermes-install.sh"))
        self.assertIn("false; }", chain)
        self.assertRegex(imagecmds.HERMES_INSTALLER_SHA256, r"^[0-9a-f]{64}$")


class HelpersLineTests(Fixture):
    def test_the_line_before_the_probes_says_so(self):
        out = []
        with mock.patch.object(container, "count_clis", lambda environ=None: ("claude",)), \
                mock.patch.object(container, "_session_program", lambda cli, which: "/bin/" + cli):
            container.helpers_in_use(self.project, {"claude": True}, None, {}, out.append)
        self.assertIn("helpers in use (counted before the sign in probes, from login files):", out[0])


class SeedCountsTests(Tmp):
    def test_the_counts_line_adds_up_when_replaced_files_were_the_same(self):
        store, root = self.base / "store", self.base / "root"
        root.mkdir()
        stage = self.home / seed.STAGE_DIR
        for name in ("agents.yaml", "rules.yaml", "units.yaml"):
            put(stage, name, b"same\n")
            put(root, name, b"same\n")
        put(stage, "agents.yaml", b"new\n")
        mark = self.home / seed.REPLACE_MARK
        mark.write_text("1\n")
        out = []
        seed.place(self.home, root, out.append, "toy")
        said = "\n".join(out)
        self.assertIn("seed counts: placed 0 + replaced 3 (1 differed and are named below, 2 were the same file) + skipped 0 + merged 0 (shadow rows, approval template) = 3 staged files.", said)
        self.assertIn("the seed replaced agents.yaml", said)
        self.assertTrue(out[-1].startswith("project toy: seeded 0 files, replaced 3"))


class SessionStoreTests(Tmp):
    def setUp(self):
        super().setUp()
        self.store = self.base / "store"
        self.tree = self.home / snapshot.SESSION_PATHS[0]
        self.tree.mkdir(parents=True)
        self.lines, self.seen = [], {}

    def save(self, force=True):
        return sessionstore.save_changed(self.store, self.home, self.seen, self.lines.append, force=force)

    def test_restore_counts_units_not_files(self):
        for i in range(5):
            (self.tree / f"s{i}.json").write_text("{}")
        self.save()
        got = []
        n = sessionstore.restore(self.store, self.base / "fresh", out=got.append)
        self.assertEqual(n, 1, "a session folder is one unit, as the save counts it")
        self.assertIn("restored 1 agents", got[0])

    def test_a_file_over_the_cap_is_skipped_and_named_and_the_three_largest_are_said(self):
        (self.tree / "big.bin").write_bytes(b"x" * 1024)
        with mock.patch.object(sessionstore, "FILE_CAP", 512):
            self.save()
        said = "\n".join(self.lines)
        self.assertIn("1 file(s) over the 0 MB file cap were not saved", said)
        self.assertIn("big.bin 1 KB", said)
        self.assertFalse((self.store / sessionstore.STORE / "home" / snapshot.SESSION_PATHS[0] / "big.bin").exists())

    def test_the_largest_line_names_units_and_sizes_when_a_megabyte_was_written(self):
        (self.tree / "a.bin").write_bytes(b"x" * (1100 * 1024))
        self.save()
        self.assertTrue(any(x.startswith("Session store: largest saved: " + snapshot.SESSION_PATHS[0] + " ") and "KB" in x for x in self.lines))


class PruneTests(Tmp):
    """The guide's ask 1: the save deletes only inside <store>/sessions."""

    def setUp(self):
        super().setUp()
        self.store = self.base / "store"
        self.tree = self.home / snapshot.SESSION_PATHS[0]
        self.tree.mkdir(parents=True)
        self.dest = self.store / sessionstore.STORE / "home" / snapshot.SESSION_PATHS[0]
        self.guarded = {name: put(self.store, name, b"keep") for name in ("logins/codex/auth.json", "ledger.jsonl", "logbook.jsonl", "rules.yaml")}

    def tree_copy(self, skipped=None):
        return sessionstore._copy_tree(self.tree, self.dest, sessionstore.UNIT_CAP, skipped, self.store / sessionstore.STORE)

    def assert_guarded(self):
        for path in self.guarded.values():
            self.assertEqual(path.read_bytes(), b"keep", path.name)

    def test_a_file_the_source_dropped_is_deleted_from_the_stored_copy_only(self):
        (self.tree / "a.json").write_text("{}")
        (self.tree / "b.json").write_text("{}")
        self.tree_copy()
        (self.tree / "b.json").unlink()
        self.tree_copy()
        self.assertTrue((self.dest / "a.json").exists())
        self.assertFalse((self.dest / "b.json").exists())
        self.assertTrue((self.tree / "a.json").exists())
        self.assert_guarded()

    def test_an_empty_source_deletes_nothing(self):
        (self.tree / "a.json").write_text("{}")
        self.tree_copy()
        (self.tree / "a.json").unlink()
        self.tree_copy()
        self.assertTrue((self.dest / "a.json").exists())
        self.assert_guarded()

    def test_an_unreadable_source_deletes_nothing(self):
        (self.tree / "a.json").write_text("{}")
        (self.tree / "sub").mkdir()
        (self.tree / "sub" / "c.json").write_text("{}")
        self.tree_copy()
        real_walk = os.walk

        def failing(top, *a, **kw):
            if Path(top) == self.tree and kw.get("onerror"):
                kw["onerror"](OSError("denied"))
                return iter(())
            return real_walk(top, *a, **kw)
        with mock.patch.object(os, "walk", failing):
            self.tree_copy()
        self.assertTrue((self.dest / "a.json").exists() and (self.dest / "sub" / "c.json").exists())

    def test_a_link_in_the_stored_copy_is_unlinked_never_followed(self):
        (self.tree / "a.json").write_text("{}")
        self.tree_copy()
        outside = put(self.base, "outside/precious", b"precious")
        os.symlink(outside, self.dest / "old-link")
        os.symlink(outside.parent, self.dest / "old-dir-link")
        self.tree_copy()
        self.assertEqual(outside.read_bytes(), b"precious")
        self.assertFalse(os.path.lexists(self.dest / "old-link"))
        self.assertTrue(os.path.lexists(self.dest / "old-dir-link"), "a folder link is not walked, so it is left, never followed")
        self.assert_guarded()

    def test_a_stored_folder_that_is_a_link_or_outside_the_store_is_never_pruned(self):
        outside = put(self.base, "outside/precious", b"precious")
        (self.tree / "a.json").write_text("{}")
        self.dest.parent.mkdir(parents=True)
        os.symlink(outside.parent, self.dest)
        self.tree_copy()
        self.assertEqual(outside.read_bytes(), b"precious")
        self.assertEqual(sessionstore._prune(outside.parent, set(), self.store / sessionstore.STORE), 0, "outside the sessions folder")
        self.assertEqual(sessionstore._prune(self.dest, set(), None), 0, "no base, no delete")
        self.assertEqual(outside.read_bytes(), b"precious")
        self.assert_guarded()

    def test_a_whole_save_leaves_logins_ledger_logbook_and_rules_alone(self):
        (self.tree / "a.json").write_text("{}")
        sessionstore.save_changed(self.store, self.home, {}, lambda line: None, force=True)
        (self.tree / "a.json").unlink()
        sessionstore.save_changed(self.store, self.home, {}, lambda line: None, force=True)
        self.assert_guarded()


if __name__ == "__main__":
    unittest.main()
