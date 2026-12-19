"""G-0346: the sign in folders of Cursor and Grok Build are login paths, like the other helpers'."""
import tempfile
import unittest
from pathlib import Path

from deploy import logins, snapshot


class CursorGrokLoginTests(unittest.TestCase):
    def test_both_folders_are_login_paths_with_no_known_credential_file(self):
        self.assertEqual(snapshot.LOGIN_PATHS["cursor"], (".cursor",))
        self.assertEqual(snapshot.LOGIN_PATHS["grok"], (".grok",))
        self.assertNotIn("cursor", snapshot.LOGIN_FILES)
        self.assertNotIn("grok", snapshot.LOGIN_FILES)

    def test_a_file_under_either_folder_is_allowed_and_a_look_alike_is_not(self):
        for rel in (".cursor/mcp.json", ".grok/config.toml", ".cursor/a/b.json"):
            self.assertTrue(logins.allowed(rel), rel)
        for rel in (".cursorrules", ".groking", ".grok2/x", "cursor/mcp.json"):
            self.assertFalse(logins.allowed(rel), rel)
        self.assertFalse(logins.safe_rel(".cursor/../x"))

    def test_a_snapshot_leaves_both_folders_out(self):
        for rel in (".cursor/mcp.json", ".grok/config.toml"):
            self.assertTrue(snapshot.is_login_path(rel) if hasattr(snapshot, "is_login_path") else
                            any(rel == p or rel.startswith(p + "/") for p in snapshot.LOGIN_EXCLUDES), rel)
        self.assertFalse(any(".cursorrules" == p or ".cursorrules".startswith(p + "/") for p in snapshot.LOGIN_EXCLUDES))

    def test_the_report_lists_both_as_absent_without_a_folder(self):
        self.assertFalse(logins.present(None)["cursor"])
        self.assertFalse(logins.present(None)["grok"])

    def test_present_sees_a_folder_on_the_volume(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".cursor").mkdir()
            (Path(d) / ".cursor" / "mcp.json").write_text("{}")
            got = logins.present(d)
            self.assertTrue(got["cursor"])
            self.assertFalse(got["grok"])


if __name__ == "__main__":
    unittest.main()
