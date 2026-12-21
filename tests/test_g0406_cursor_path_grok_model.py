"""G-0406: Cursor keeps its credential in `.config/cursor/auth.json`, and Grok lists one model.

The owner's login folder on the Volume (names only, 2026-12-21) holds `.config/cursor/auth.json` and `.cursor/`. A slice that
copied only `.cursor` timed out on Cursor's first turn. `grok models` printed one model, `grok-4.7`. No credential value here.
"""
import tempfile
import unittest
from pathlib import Path

from deploy import logins, snapshot
from umwayi import modelrows, routetable


class CursorPathTests(unittest.TestCase):
    def test_config_cursor_is_a_cursor_login_path_and_is_kept_out_of_a_snapshot(self):
        self.assertIn(".config/cursor", snapshot.LOGIN_PATHS["cursor"])
        self.assertIn(".cursor", snapshot.LOGIN_PATHS["cursor"])
        for rel in (".config/cursor", ".config/cursor/auth.json", ".cursor/cli-config.json"):
            self.assertTrue(snapshot.is_login_path(rel), rel)
        self.assertFalse(snapshot.is_login_path(".config/cursorrules"))
        self.assertTrue(logins.safe_rel(".config/cursor"))

    def test_a_planted_credential_at_config_cursor_never_enters_a_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            (home / ".config" / "cursor").mkdir(parents=True)
            (home / ".config" / "cursor" / "auth.json").write_text("PLANTED-NOT-A-REAL-VALUE", encoding="utf-8")
            (home / "notes.txt").write_text("keep", encoding="utf-8")
            names = [p.relative_to(home).as_posix() for p in home.rglob("*") if p.is_file()]
            kept = [n for n in names if not snapshot.is_login_path(n)]
            self.assertEqual(kept, ["notes.txt"])

    def test_the_volume_folder_with_only_config_cursor_counts_as_cursor_present(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".config" / "cursor").mkdir(parents=True)
            (Path(d) / ".config" / "cursor" / "auth.json").write_text("{}", encoding="utf-8")
            self.assertTrue(logins.present(d)["cursor"])


class GrokModelTests(unittest.TestCase):
    def test_grok_lists_exactly_the_one_model_its_cli_printed(self):
        self.assertEqual(modelrows.MODELS["grok"], ("grok-4.7",))

    def test_the_route_candidates_are_that_model_then_none(self):
        self.assertEqual(routetable.get("grok").candidates, ("grok-4.7", None))
        self.assertIsNone(routetable.get("grok").candidates[-1])


if __name__ == "__main__":
    unittest.main()
