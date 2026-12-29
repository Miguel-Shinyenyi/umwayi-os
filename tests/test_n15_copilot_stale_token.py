"""n15 (guide row G-0420 note 4): Copilot login files exist (Q-1883, no request) but the token is stale or revoked.

The first real Copilot call then ends with the CLI's own text. GitHub's page "Authentication errors" lists `Error: Authentication failed` for an
expired or revoked token and `No authentication information found` when nothing is stored. The classifier already says not_signed_in for the
first (`authentication failed`). The readiness mark of a builder (`roleseats.error_why`) must say sign_in too, so the agent is benched
for the slice (until its login changes or 24 hours) and not for 10 minutes as a plain exit_2."""
import tempfile
import unittest

from umwayi import failcause, roleseats, verdictwhy

STALE = "Error: Authentication failed. Your token may be invalid, expired, or lack the required permissions."
NONE_STORED = "Error: No authentication information found. Run copilot login"


class StaleTokenTest(unittest.TestCase):
    def test_classifier_says_not_signed_in(self):
        self.assertEqual(failcause.classify("copilot", 1, STALE)[0], failcause.NOT_SIGNED_IN)
        self.assertEqual(failcause.classify("copilot", 1, NONE_STORED)[0], failcause.NOT_SIGNED_IN)
        self.assertEqual(verdictwhy.exit_class(STALE), "no_login")

    def test_builder_mark_is_sign_in_not_exit_2(self):
        for text in (STALE, NONE_STORED):
            got = roleseats.error_why("copilot", [text], 1)
            self.assertIsNotNone(got, text)
            self.assertEqual(got[0], "sign_in", text)

    def test_mark_benches_for_the_day(self):
        with tempfile.TemporaryDirectory() as root:
            why, tail = roleseats.error_why("copilot", [STALE], 1)
            self.assertTrue(roleseats.mark_not_ready(root, "u-copilot", why, tail, now=1000, cli="copilot", home=root))
            self.assertEqual(roleseats.not_ready(root, now=1000 + 3600, home=root), {"u-copilot": "sign_in"})
            self.assertEqual(roleseats.not_ready(root, now=1000 + roleseats.LOGIN_S + 1, home=root), {})

    def test_usage_limit_line_still_wins_its_own_word(self):
        got = roleseats.error_why("copilot", ["Error: You've reached your monthly premium request limit"], 1)
        self.assertEqual(got[0], "usage_limit")

    def test_exit_zero_never_marks(self):
        self.assertIsNone(roleseats.error_why("copilot", [STALE], 0))


class CiMapTableMatchesJsonTest(unittest.TestCase):
    """n15 (G-0420 note 3): the table lists only the python test files that read a path outside tests/ and umwayi/ (W47a), so the new n08 files
    show two rows of four. This pins it: a file is in the table exactly when its entry in ci_map.json is not empty."""

    def test_every_nonempty_entry_has_a_row_and_no_empty_entry_has_one(self):
        from pathlib import Path
        from tools import ci_map
        repo = Path(__file__).resolve().parent.parent
        data = ci_map.load_map(repo / "tools" / "ci_map.json")
        text = (repo / "tools" / "ci_map_table.md").read_text(encoding="utf-8")
        for name, toks in data["python"].items():
            if name.startswith("tests/test_n08_") or name.startswith("tests/test_n15_"):
                self.assertEqual(f"| `{name}` |" in text, bool(toks), name)


if __name__ == "__main__":
    unittest.main()
