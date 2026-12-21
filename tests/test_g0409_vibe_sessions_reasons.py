"""G-0409 (owner order 2026-12-21, after the tenth Modal run): vibe's sessions are kept across slices, an id in a failure line stays
readable, and the login write back line names the CLI it refused.

Everything runs on temporary folders. No account, no `modal` and no real CLI exist here."""
from __future__ import annotations

import io
import tarfile
import tempfile
import unittest
from pathlib import Path

from deploy import container, logins, snapshot

ID = "ff3b4361-3075-c074-5923-588fd25e1928"


def names_of(home):
    with tempfile.TemporaryDirectory() as store:
        assert snapshot.save(home, Path(store)) is not None
        with tarfile.open(next(Path(store).glob("snap-*.tar"))) as t:
            return {m.name.removeprefix("./") for m in t.getmembers()}


class VibeSessionTests(unittest.TestCase):
    def test_the_vibe_session_folder_is_kept_and_the_sign_in_files_are_not(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            (home / ".vibe/logs/session/unified/s1").mkdir(parents=True)
            (home / ".vibe/logs/session/unified/s1/messages.jsonl").write_text("{}", encoding="utf-8")
            (home / ".vibe/logs/session/.install-keys.json").write_text("{}", encoding="utf-8")
            (home / ".vibe/oidc_tokens.json").write_text("{}", encoding="utf-8")
            (home / ".vibe/mcp_oauth_tokens.json").write_text("{}", encoding="utf-8")
            (home / ".vibe/auth_mechanism.json").write_text("{}", encoding="utf-8")
            names = names_of(home)
        self.assertIn(".vibe/logs/session/unified/s1/messages.jsonl", names)
        for left in (".vibe/logs/session/.install-keys.json", ".vibe/oidc_tokens.json", ".vibe/mcp_oauth_tokens.json",
                     ".vibe/auth_mechanism.json"):
            self.assertNotIn(left, names)

    def test_a_credential_named_file_inside_the_kept_folder_is_still_left_out(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            (home / ".vibe/logs/session/unified").mkdir(parents=True)
            (home / ".vibe/logs/session/unified/ok.jsonl").write_text("{}", encoding="utf-8")
            (home / ".vibe/logs/session/unified/.install-keys.json").write_text("{}", encoding="utf-8")
            names = names_of(home)
        self.assertIn(".vibe/logs/session/unified/ok.jsonl", names)
        self.assertNotIn(".vibe/logs/session/unified/.install-keys.json", names)

    def test_the_path_is_a_session_path_and_has_no_credential_like_word(self):
        self.assertIn(".vibe/logs/session/unified", snapshot.SESSION_PATHS)
        self.assertNotIn(".vibe/logs/session", snapshot.SESSION_PATHS)
        for word in ("auth", "cred", "token", "secret", "key", "oauth"):
            self.assertNotIn(word, ".vibe/logs/session/unified")
        self.assertTrue(snapshot.is_session_path(".vibe/logs/session/unified/s1/x.jsonl"))
        self.assertFalse(snapshot.is_login_path("./.vibe/logs/session/unified/s1/x.jsonl"))
        self.assertTrue(snapshot.is_login_path("./.vibe/oidc_tokens.json"))


class ReasonTests(unittest.TestCase):
    def test_a_short_line_with_an_id_keeps_its_words(self):
        self.assertEqual(container.scrub_head(f"Error: session {ID} not found"), "Error: session <id> not found")
        self.assertEqual(container.scrub_head('{"error": "Session %s not found"}' % ID), '"error": "Session <id> not found"')

    def test_a_line_that_is_only_an_id_prints_the_placeholder(self):
        self.assertIsNone(container.scrub_head(ID))  # G-0410: a line that is only an id has no words to show

    def test_a_secret_is_still_scrubbed_beside_an_id(self):
        out = container.scrub_head(f"Error session {ID} key=abcdefghijklmnopqrstuvwxyz0123456789")
        self.assertNotIn("abcdefghijklmnop", out or "")
        self.assertNotIn(ID, out or "")

    def test_an_email_and_a_long_word_are_still_removed(self):
        out = container.scrub_head("Error for a@b.com abcdefghijklmnopqrstuvwxyz0123456789 failed") or ""
        self.assertNotIn("a@b.com", out)
        self.assertNotIn("abcdefghijklmnopqrstuvwxyz", out)


class RefusalNameTests(unittest.TestCase):
    def test_the_refusal_names_the_cli_and_a_fixed_word_and_no_file_name(self):
        with tempfile.TemporaryDirectory() as d:
            mount = Path(d)
            (mount / ".vibe").mkdir()
            (mount / ".vibe/config.toml").write_text("a", encoding="utf-8")
            (mount / ".vibe/big").write_text("a", encoding="utf-8")
            payload = {".vibe/config.toml": b"b", ".vibe/big": b"x" * (logins.MAX_FILE + 1), ".codex/auth.json": b"c", "../x": b"d"}
            named = logins.refusals(mount, payload)
        self.assertEqual(named, ["codex (missing_file)", "unknown (path)", "vibe (too_big)"])
        for entry in named:
            self.assertNotIn("config", entry)
            self.assertNotIn("/", entry)

    def test_the_end_of_a_slice_prints_the_second_line_only_when_something_was_refused(self):
        lines = []
        with tempfile.TemporaryDirectory() as d:
            base, home = Path(d) / "vol", Path(d) / "home"
            (base / ".vibe").mkdir(parents=True)
            (base / ".vibe/config.toml").write_text("old", encoding="utf-8")
            (home / ".vibe").mkdir(parents=True)
            (home / ".vibe/config.toml").write_text("new", encoding="utf-8")
            project = type("P", (), {"id": "toy", "home": str(home), "user": "u"})()
            container._end_logins(project, str(base), lambda payload: (0, 1), lambda: None, lines.append)
        self.assertTrue(any("refused: 1" in line for line in lines), lines)
        self.assertTrue(any("sign in files refused:" in line for line in lines), lines)

    def test_a_clean_write_back_prints_no_refused_line(self):
        lines = []
        with tempfile.TemporaryDirectory() as d:
            base, home = Path(d) / "vol", Path(d) / "home"
            (base / ".vibe").mkdir(parents=True)
            (base / ".vibe/config.toml").write_text("old", encoding="utf-8")
            (home / ".vibe").mkdir(parents=True)
            (home / ".vibe/config.toml").write_text("new", encoding="utf-8")
            project = type("P", (), {"id": "toy", "home": str(home), "user": "u"})()
            container._end_logins(project, str(base), lambda payload: (1, 0), lambda: None, lines.append)
        self.assertFalse(any("sign in files refused" in line for line in lines), lines)


if __name__ == "__main__":
    unittest.main()
