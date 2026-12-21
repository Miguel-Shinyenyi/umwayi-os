"""G-0410 (owner run 9, round 5, 2026-12-21): a lost session is created again and is not called a sign in fault, a long id does not
erase a reason line, Hermes's state is kept by the project snapshot, and a leftover temporary file does not stop a write back."""
from __future__ import annotations

import os
import pathlib
import sys
import tarfile
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from deploy import container, logins, snapshot  # noqa: E402
from umwayi import clisession  # noqa: E402

KEYRING = "Reading API keys from the system keyring (set them as environment variables to skip this)"


class LostSessionTests(unittest.TestCase):
    def test_vibe_session_not_found_is_a_plain_failure_not_a_sign_in_fault(self):
        text = KEYRING + "\nError: Session not found: ff3b4361-3075-c074-5923-588fd25e1928"
        self.assertEqual(clisession.fail_word(text), "no_answer")

    def test_the_other_words_of_a_gone_session(self):
        for text in ("no rollout found for thread id abc", "Error: no such session", "unknown session abc", "thread abc not found",
                     "Conversation does not exist"):
            self.assertEqual(clisession.fail_word(text), "no_answer", text)

    def test_a_real_login_text_is_still_a_sign_in_fault(self):
        for text in ("Error: please log in again", "401 Unauthorized", "Please authenticate first", "Run vibe --setup"):
            self.assertEqual(clisession.fail_word(text), "not_signed_in", text)

    def test_a_gone_session_that_also_asks_for_a_login_is_a_sign_in_fault(self):
        self.assertEqual(clisession.fail_word("Session not found. Please log in again."), "not_signed_in")

    def test_the_keyring_notice_alone_is_not_a_sign_in_fault(self):
        self.assertEqual(clisession.fail_word(KEYRING + "\nsomething else went wrong"), "no_answer")

    def test_the_resume_flow_creates_again_for_no_answer_only(self):
        src = (REPO / "deploy" / "container.py").read_text(encoding="utf-8")
        self.assertIn('if word != "no_answer" and (word != "not_signed_in" or clisession.resume_gives_up(', src)  # G-0411: no_answer and a sign in word both fall through to create() unless the resume gives up


class ScrubTests(unittest.TestCase):
    def test_a_hermes_id_inside_a_short_line_stays_readable(self):
        line = "Error: Session local-" + "ab" * 32 + " not found"
        self.assertEqual(container.scrub_head(line), "Error: Session <id> not found")

    def test_a_long_hex_key_is_not_shown(self):
        shown = container.scrub_head("key " + "0123456789abcdef" * 4)
        self.assertNotIn("0123456789abcdef", shown or "")

    def test_an_email_is_still_removed(self):
        self.assertNotIn("@", container.scrub_head("Error: user a@b.example failed") or "")


class HermesKeptTests(unittest.TestCase):
    def test_state_files_and_sessions_are_kept_and_sign_in_files_are_not(self):
        for rel in (".hermes/state.db", ".hermes/state.db-wal", ".hermes/state.db-shm", ".hermes/sessions/x.jsonl"):
            self.assertTrue(snapshot.is_session_path(rel), rel)
        for rel in (".hermes/auth.json", ".hermes/config.yaml", ".hermes/shared/nous_auth.json", ".hermes/.env"):
            self.assertFalse(snapshot.is_session_path(rel), rel)

    def test_a_snapshot_keeps_the_state_and_never_a_planted_hermes_credential(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp) / "home"
            for rel, data in ((".hermes/state.db", b"db"), (".hermes/sessions/a.jsonl", b"s"), (".hermes/auth.json", b"PLANTED"),
                              (".hermes/shared/nous_auth.json", b"PLANTED"), (".hermes/.env", b"PLANTED"), (".hermes/config.yaml", b"c")):
                path = home / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            archive = pathlib.Path(tmp) / "snap.tar"
            with tarfile.open(archive, "w") as t:
                snapshot._add_sessions(t, home)
            with tarfile.open(archive) as t:
                names = {snapshot._rel(m.name) for m in t.getmembers()}
                data = b"".join(t.extractfile(m).read() for m in t.getmembers() if m.isfile())
            self.assertIn(".hermes/state.db", names)
            self.assertIn(".hermes/sessions/a.jsonl", names)
            self.assertNotIn(".hermes/auth.json", names)
            self.assertNotIn(".hermes/shared/nous_auth.json", names)
            self.assertNotIn(".hermes/.env", names)
            self.assertNotIn(b"PLANTED", data)

    def test_the_hand_off_list_names_the_shared_memory_file(self):
        self.assertIn("state.db-shm", container.HERMES_STATE_FILES)
        self.assertNotIn(".env", container.HERMES_STATE_FILES)


class WriteBackTests(unittest.TestCase):
    def test_a_leftover_temporary_file_does_not_stop_a_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            mount = pathlib.Path(tmp) / "vol"
            path = mount / ".hermes" / "auth.json"
            path.parent.mkdir(parents=True)
            path.write_bytes(b"old")
            (path.parent / ".auth.json.tmp").write_bytes(b"stale")
            written, refused = logins.write_back(mount, {".hermes/auth.json": b"new"})
            self.assertEqual((written, refused), (1, 0))
            self.assertEqual(path.read_bytes(), b"new")
            self.assertFalse((path.parent / ".auth.json.tmp").exists())

    def test_collect_and_write_back_take_every_changed_file_of_the_cli_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            mount, home = pathlib.Path(tmp) / "vol", pathlib.Path(tmp) / "home"
            files = (".hermes/auth.json", ".hermes/config.yaml", ".hermes/shared/nous_auth.json", ".vibe/oidc_tokens.json",
                     ".codex/auth.json", ".cursor/cli-config.json", ".config/cursor/auth.json", ".gemini/config/x.json")
            for rel in files:
                for base, data in ((mount, b"1"), (home, b"2")):
                    path = base / rel
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
            new = home / ".hermes" / "state.db"
            new.write_bytes(b"new")
            payload = logins.collect(mount, home)
            self.assertEqual(sorted(payload), sorted(files))
            self.assertEqual(logins.write_back(mount, payload), (len(files), 0))
            self.assertEqual(logins.refusals(mount, payload), [])


if __name__ == "__main__":
    unittest.main()
