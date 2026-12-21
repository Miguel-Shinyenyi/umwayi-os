"""G-0380 (queue rows Q-1081 to Q-1084): the faults the fourth Modal session probe test showed.

Muse resumes a session only in the folder it was made in, so the record keeps where (`cwd`). The history folders of droid, copilot,
kimi and grok that were seen by name are kept in a snapshot while every credential stays out. The codex models that a ChatGPT account
refused are not probed again. amp's callback URL prompt reads as not signed in.

Everything runs on temporary folders. No account, no `modal` and no real CLI exist here."""
from __future__ import annotations

import os
import tarfile
import tempfile
import types
import unittest
from pathlib import Path

from deploy import snapshot
from deploy.container import muse_places
from umwayi import clisession, helpersession, modelrows

FAKE = "tok" + "en-" + "FAKE-0123456789abcdef"  # built by concatenation: no key-shaped literal


def setUpModule():  # G-0390 (Q-1146): per agent is the default; these tests describe the shared design, so they run with shared_sessions on
    import os as _os
    from unittest import mock as _mock
    patcher = _mock.patch.dict(_os.environ, {"UMWAYI_SHARED_SESSIONS": "1"})
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


def put(home, rel, data=b"x"):
    path = Path(home) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class MusePlacesTests(unittest.TestCase):
    def sess(self, resume, record=None):
        return types.SimpleNamespace(resume=resume, record=record)

    def test_a_new_session_is_made_in_the_agent_folder(self):
        self.assertEqual(muse_places("muse", self.sess(False), "/w"), [("agent", "/w")])

    def test_a_new_session_without_an_agent_folder_is_made_in_the_probe_folder(self):
        self.assertEqual(muse_places("muse", self.sess(False), None), [("probe", None)])

    def test_a_record_with_a_word_resumes_only_there(self):
        self.assertEqual(muse_places("muse", self.sess(True, {"cwd": "probe"}), "/w"), [("probe", None)])
        self.assertEqual(muse_places("muse", self.sess(True, {"cwd": "agent"}), "/w"), [("agent", "/w")])

    def test_an_older_record_tries_both_places(self):
        self.assertEqual(muse_places("muse", self.sess(True, {}), "/w"), [("agent", "/w"), ("probe", None)])

    def test_another_cli_has_one_try_and_no_word(self):
        self.assertEqual(muse_places("codex", self.sess(True, {"cwd": "agent"}), "/w"), [(None, None)])


class RecordTests(unittest.TestCase):
    def test_note_start_keeps_the_folder_word_and_rejects_others(self):
        with tempfile.TemporaryDirectory() as d:
            s = helpersession.Session.__new__(helpersession.Session)
            s.locked, s.record, s.generation = True, None, 1
            s.root, s.agent_name, s.platform, s.project = Path(d), "u-muse", "muse", "p"
            self.assertTrue(s.note_start(cwd="agent"))
            self.assertEqual(helpersession.read_record(Path(d), "shared-muse").get("cwd"), "agent")
            s.record = helpersession.read_record(Path(d), "shared-muse")
            self.assertTrue(s.note_start(cwd="/etc"))  # not a word: the older one stays
            self.assertEqual(helpersession.read_record(Path(d), "shared-muse").get("cwd"), "agent")


class HistoryTests(unittest.TestCase):
    def test_history_folders_are_kept_and_credentials_stay_out(self):
        with tempfile.TemporaryDirectory() as d:
            home, store = Path(d) / "home", Path(d) / "store"
            home.mkdir()
            store.mkdir()
            put(home, ".factory/sessions/a/s.jsonl")
            put(home, ".factory/auth.v2.file", FAKE.encode())
            put(home, ".copilot/session-state/x/events.jsonl")
            put(home, ".copilot/config.json", FAKE.encode())
            put(home, ".kimi-code/sessions/k/m.json")
            put(home, ".kimi-code/credentials/c.json", FAKE.encode())
            put(home, ".grok/sessions/g/s.json")
            put(home, ".grok/config.toml", FAKE.encode())
            put(home, ".codex/auth.json", FAKE.encode())
            self.assertIsNotNone(snapshot.save(home, store))
            tar = next(store.glob("snap-*.tar"))
            with tarfile.open(tar) as t:
                names = [n[2:] if n.startswith("./") else n for n in t.getnames()]
                blob = b"".join(t.extractfile(m).read() for m in t.getmembers() if m.isfile())
            for kept in (".factory/sessions/a/s.jsonl", ".copilot/session-state/x/events.jsonl", ".kimi-code/sessions/k/m.json",
                         ".grok/sessions/g/s.json"):
                self.assertIn(kept, names)
            for left in (".factory/auth.v2.file", ".copilot/config.json", ".kimi-code/credentials/c.json", ".grok/config.toml",
                         ".codex/auth.json"):
                self.assertNotIn(left, names)
            self.assertNotIn(FAKE.encode(), blob)

    def test_no_session_path_has_a_credential_like_name(self):
        for path in snapshot.SESSION_PATHS:
            for word in ("auth", "cred", "token", "secret", "key", "oauth"):
                self.assertNotIn(word, path.lower())
        self.assertFalse(any(p.startswith(".config") or (p.startswith(".vibe") and p != ".vibe/logs/session/unified") or (p.startswith(".gemini") and p != ".gemini/antigravity-cli/conversations") or (p.startswith(".codex") and p != ".codex/sessions") for p in snapshot.SESSION_PATHS))  # G-0383: agy conversations and codex sessions are kept, nothing else of those folders


class ModelAndSigninTests(unittest.TestCase):
    def test_the_nine_refused_codex_models_are_listed_and_the_working_ones_are_not(self):
        self.assertEqual(len(modelrows.UNSUPPORTED), 9)
        for m in ("gpt-6-luna", "gpt-5.6-terra", "gpt-5.6-luna"):
            self.assertNotIn(modelrows.row_name("codex", m), modelrows.UNSUPPORTED)
        self.assertTrue(all(n.startswith("codex:") and n.split(":", 1)[1] in modelrows.MODELS["codex"] for n in modelrows.UNSUPPORTED))

    def test_a_callback_url_prompt_reads_as_not_signed_in(self):
        self.assertEqual(clisession.fail_word("Paste the callback URL here to finish"), "not_signed_in")


if __name__ == "__main__":
    unittest.main()
