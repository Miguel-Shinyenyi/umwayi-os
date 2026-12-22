"""G-0442: the session stores of Muse and Cursor are kept between slices, and their sign in files are not."""
import pathlib
import tarfile
import tempfile
import unittest

from deploy import snapshot


class SessionStoreTests(unittest.TestCase):
    def test_the_two_stores_are_session_paths_and_their_logins_are_not(self):
        for rel in (".local/share/muse/sessions/2026/12/22/abc/x.jsonl", ".cursor/chats/h1/id1/store.db", ".cursor/chats/h1/id1/meta.json"):
            self.assertTrue(snapshot.is_session_path(rel), rel)
        for rel in (".config/muse/auth.json", ".config/muse/trust.json", ".cursor/cli-config.json", ".cursor/agent-cli-state.json",
                    ".cursor/mcp.json", ".local/share/muse/session-index.db"):
            self.assertFalse(snapshot.is_session_path(rel), rel)

    def test_a_snapshot_keeps_the_stores_and_never_a_planted_credential(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp) / "home"
            for rel in (".local/share/muse/sessions/2026/12/22/abc/events.jsonl", ".cursor/chats/h1/id1/store.db", ".cursor/chats/h1/id1/meta.json",
                        ".config/muse/auth.json", ".cursor/cli-config.json", ".cursor/mcp.json"):
                path = home / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"PLANTED" if "auth" in rel or "config" in rel or "mcp" in rel else b"s")
            archive = pathlib.Path(tmp) / "snap.tar"
            with tarfile.open(archive, "w") as t:
                snapshot._add_sessions(t, home)
            with tarfile.open(archive) as t:
                names = {snapshot._rel(m.name) for m in t.getmembers()}
                data = b"".join(t.extractfile(m).read() for m in t.getmembers() if m.isfile())
            for rel in (".local/share/muse/sessions/2026/12/22/abc/events.jsonl", ".cursor/chats/h1/id1/store.db", ".cursor/chats/h1/id1/meta.json"):
                self.assertIn(rel, names)
            for rel in (".config/muse/auth.json", ".cursor/cli-config.json", ".cursor/mcp.json"):
                self.assertNotIn(rel, names)
            self.assertNotIn(b"PLANTED", data)


if __name__ == "__main__":
    unittest.main()
