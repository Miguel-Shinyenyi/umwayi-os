"""G-0364: a helper keeps ONE session per project for the whole build, so on Modal the session history must survive the end of a
slice while the sign in does not, a slice log must say what each start did about its session, and a seed must say that it
does not warm the helpers.

Everything runs on temporary folders with planted fake files. No account, no `modal` and no real CLI exist here."""
from __future__ import annotations

import hashlib
import io
import os
import tarfile
import tempfile
import types
import unittest
from pathlib import Path

from deploy import logins, seed, snapshot
from umwayi import helpersession

CRED = b"planted-fake-credential-" + b"z" * 12
SESSION = b'{"type":"user","text":"an earlier turn of the one session"}\n'


def put(base, rel, data=CRED):
    path = Path(base) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def names_in(tar_path):
    with tarfile.open(tar_path) as t:
        return [m.name for m in t.getmembers()]


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home, self.store = self.base / "home", self.base / "store"
        self.home.mkdir()


class SnapshotKeepsSessionsTests(Base):
    def plant(self):
        put(self.home, "root/work.txt", b"work\n")
        put(self.home, ".claude/.credentials.json")
        put(self.home, ".claude/settings.json")
        put(self.home, ".claude/projects/-root/abc.jsonl", SESSION)
        put(self.home, ".claude.json")
        put(self.home, ".codex/auth.json")
        put(self.home, ".codex/sessions/2026/x.jsonl", SESSION)

    def test_a_planted_session_is_kept_and_every_credential_is_left_out(self):
        self.plant()
        self.assertEqual(snapshot.save(self.home, self.store), 1)
        tar = self.store / "snap-00000001.tar"
        names = names_in(tar)
        self.assertIn("./.claude/projects/-root/abc.jsonl", names)
        self.assertIn("./root/work.txt", names)
        for gone in ("./.claude/.credentials.json", "./.claude/settings.json", "./.claude.json", "./.codex",
                     "./.codex/auth.json", "./.codex/sessions/2026/x.jsonl"):
            self.assertNotIn(gone, names)
        self.assertNotIn(CRED, tar.read_bytes())

    def test_restore_puts_the_session_back_and_nothing_of_the_sign_in(self):
        self.plant()
        snapshot.save(self.home, self.store)
        fresh = self.base / "fresh"
        self.assertEqual(snapshot.restore(self.store, fresh), 1)
        self.assertEqual((fresh / ".claude/projects/-root/abc.jsonl").read_bytes(), SESSION)
        self.assertEqual((fresh / "root/work.txt").read_bytes(), b"work\n")
        self.assertFalse((fresh / ".claude/.credentials.json").exists())
        self.assertFalse((fresh / ".claude.json").exists())
        self.assertFalse((fresh / ".codex").exists())

    def test_an_older_snapshot_that_holds_a_credential_beside_a_session_loses_only_the_credential(self):
        self.store.mkdir()
        tar = self.store / "snap-00000001.tar"
        with tarfile.open(tar, "w") as t:
            for name, data in ((".", None), ("./.claude", None), ("./.claude/.credentials.json", CRED),
                               ("./.claude/projects", None), ("./.claude/projects/p", None),
                               ("./.claude/projects/p/s.jsonl", SESSION)):
                info = tarfile.TarInfo(name)
                if data is None:
                    info.type = tarfile.DIRTYPE
                    info.mode = 0o755
                    t.addfile(info)
                else:
                    info.size = len(data)
                    info.mode = 0o600
                    t.addfile(info, io.BytesIO(data))
        (self.store / "snap-00000001.tar.sha256").write_text(hashlib.sha256(tar.read_bytes()).hexdigest() + "\n")
        self.assertEqual(snapshot.restore(self.store, self.home), 1)
        self.assertTrue((self.home / ".claude/projects/p/s.jsonl").is_file())
        self.assertFalse((self.home / ".claude/.credentials.json").exists())

    def test_a_link_and_a_huge_session_file_are_left_out(self):
        put(self.home, ".claude/projects/p/ok.jsonl", SESSION)
        outside = put(self.base, "outside/secret.txt", b"outside")
        os.symlink(outside, self.home / ".claude/projects/p/link.jsonl")
        big = put(self.home, ".claude/projects/p/big.jsonl", b"x")
        old = snapshot.SESSION_MAX_FILE
        snapshot.SESSION_MAX_FILE = 0
        try:
            snapshot.save(self.home, self.store)
        finally:
            snapshot.SESSION_MAX_FILE = old
        names = names_in(self.store / "snap-00000001.tar")
        self.assertNotIn("./.claude/projects/p/link.jsonl", names)
        self.assertNotIn("./.claude/projects/p/big.jsonl", names)
        self.assertTrue(big.is_file())

    def test_a_link_in_place_of_the_session_folder_is_not_followed(self):
        outside = put(self.base, "outside/p/secret.jsonl", b"outside")
        (self.home / ".claude").mkdir()
        os.symlink(outside.parent.parent, self.home / ".claude/projects")
        snapshot.save(self.home, self.store)
        self.assertEqual([n for n in names_in(self.store / "snap-00000001.tar") if "secret" in n], [])

    def test_only_the_claude_session_path_is_kept_and_the_rule_for_every_other_cli_stays(self):
        self.assertEqual(snapshot.SESSION_PATHS[0], ".claude/projects")  # G-0380 added four more history folders, see test_g0380
        self.assertEqual(snapshot.session_parents()[0], ".claude")
        for name in (".claude/.credentials.json", ".claude.json", ".claude", ".claude/projectsx", ".codex/sessions/a"):
            self.assertTrue(snapshot.is_login_path(name), name)
        for name in (".claude/projects", "./.claude/projects/a/b.jsonl"):
            self.assertFalse(snapshot.is_login_path(name), name)

    def test_a_snapshot_without_a_session_has_no_claude_entry_at_all(self):
        put(self.home, ".claude/.credentials.json")
        put(self.home, "root/work.txt", b"w")
        snapshot.save(self.home, self.store)
        self.assertEqual([n for n in names_in(self.store / "snap-00000001.tar") if ".claude" in n], [])


class LoginsLeaveSessionsAloneTests(Base):
    def test_remove_deletes_the_sign_in_and_keeps_the_session(self):
        put(self.home, ".claude/.credentials.json")
        put(self.home, ".claude/backups/b")
        put(self.home, ".claude/projects/p/s.jsonl", SESSION)
        put(self.home, ".claude.json")
        put(self.home, ".codex/auth.json")
        logins.remove(self.home)
        self.assertEqual((self.home / ".claude/projects/p/s.jsonl").read_bytes(), SESSION)
        self.assertFalse((self.home / ".claude/.credentials.json").exists())
        self.assertFalse((self.home / ".claude/backups").exists())
        self.assertFalse((self.home / ".claude.json").exists())
        self.assertFalse((self.home / ".codex").exists())

    def test_remove_without_a_session_deletes_the_whole_folder_as_before(self):
        put(self.home, ".claude/.credentials.json")
        logins.remove(self.home)
        self.assertFalse((self.home / ".claude").exists())

    def test_a_session_never_goes_to_the_sign_in_volume(self):
        self.assertFalse(logins.allowed(".claude/projects/p/s.jsonl"))
        self.assertTrue(logins.allowed(".claude/.credentials.json"))
        put(self.home, ".claude/.credentials.json")
        put(self.home, ".claude/projects/p/s.jsonl", SESSION)
        link = self.home / ".claude/projects/p/l"
        os.symlink(self.base, link)  # a link inside a session path would refuse the whole CLI if it were read
        self.assertEqual(logins._files_of(str(self.home), ".claude"), [".claude/.credentials.json"])


class StartLineTests(unittest.TestCase):
    def test_the_three_fixed_lines_and_the_bare_one(self):
        fresh = types.SimpleNamespace(resume=False)
        again = types.SimpleNamespace(resume=True)
        self.assertEqual(helpersession.start_line("u-guide", fresh, "full", 2048), "Session: u-guide new, orientation full (2.0 KB)")
        self.assertEqual(helpersession.start_line("u-guide", again, None, 0), "Session: u-guide resumed, no orientation needed")
        self.assertEqual(helpersession.start_line("u-x", None, "short", 100), "Session: u-x has no session here, short orientation")
        self.assertEqual(helpersession.start_line("u-x", types.SimpleNamespace(resume=False), "short", 100),
                         "Session: u-x has no session here, short orientation")
        self.assertEqual(helpersession.start_line("u-guide", fresh, None, 0), "Session: u-guide new, orientation not given")

    def test_a_fault_gives_no_line_and_no_line_holds_a_path_or_a_key(self):
        self.assertIsNone(helpersession.start_line("u-guide", fresh_bad(), "full", "not a number"))
        for line in (helpersession.LINE_SESSION_NEW, helpersession.LINE_SESSION_RESUMED, helpersession.LINE_SESSION_NONE,
                     helpersession.LINE_SESSION_NEW_BARE):
            self.assertNotIn("/", line)
            self.assertNotIn("—", line)

    def test_the_start_of_a_run_prints_it_without_changing_the_exit_code(self):
        source = (Path(__file__).resolve().parent.parent / "umwayi" / "agents.py").read_text(encoding="utf-8")
        at = source.index("helpersession.start_line(a.name, sess, omode, osize)")
        window = source[at - 400:at + 300]
        self.assertIn("(2, 3, 64)", window)
        self.assertIn("Result(result.code,", window)


def fresh_bad():
    return types.SimpleNamespace()


class SeedNoteTests(Base):
    def setUp(self):
        super().setUp()
        self.root = self.home / "root"
        (self.root / ".git" / "info").mkdir(parents=True)
        self.lines = []

    def run_seed(self, **files):
        for rel, text in files.items():
            put(self.store, "seed/" + rel, text.encode())
        seed.apply(self.store, self.home, None, lambda *a: None, self.lines.append, "toy")
        return seed.place(self.home, self.root, self.lines.append, "toy")

    def test_a_seed_that_writes_the_main_goal_says_it_goes_through_main_goal_creation_and_the_counts_line_stays_last(self):
        self.run_seed(**{"main-goal.md": "Make a toy.\n"})
        notes = [x for x in self.lines if "Main goal:" in x]
        self.assertEqual(len(notes), 1)  # G-0367: the seed no longer says the helpers are not warmed
        self.assertIn("main goal creation", notes[0])
        self.assertNotIn("does not warm", notes[0])
        self.assertIn("seeded", self.lines[-1])

    def test_a_seed_without_the_main_goal_says_nothing_about_it(self):
        self.run_seed(**{"queue.md": "# q\n"})
        self.assertEqual([x for x in self.lines if "Main goal:" in x], [])


if __name__ == "__main__":
    unittest.main()
