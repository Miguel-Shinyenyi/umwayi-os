"""G-0595: e2e26 (2026-12-24): the Vibe builder ended with exit 2 and a sign in cause on Modal (no keyring, no MISTRAL_API_KEY). The line
was read on the Mac and in the Modal shell. A refused builder is now re-drawn from the ready agents like a tester, no try counted."""
import unittest
from pathlib import Path

from umwayi import goalrun, roleseats

LINE = "Error: Missing MISTRAL_API_KEY environment variable for mistral provider"


class VibeSignIn(unittest.TestCase):
    def test_the_real_line_marks_vibe_as_not_signed_in(self):
        self.assertEqual(roleseats.error_why("vibe", [LINE], 1)[0], "sign_in")
        self.assertEqual(roleseats.error_why("vibe", [LINE], 2)[0], "sign_in")

    def test_exit_zero_and_other_clis_do_not_mark(self):
        self.assertIsNone(roleseats.error_why("vibe", [LINE], 0))
        self.assertIsNone(roleseats.error_why("vibe", ["I wrote the word MISTRAL_API_KEY in a doc"], 1))

    def test_a_builder_is_re_drawn_for_a_sign_in_refusal(self):
        text = (Path(goalrun.__file__)).read_text(encoding="utf-8")
        self.assertIn('if (role in ("builder", "tester", "guide", "check") and res.code not in (0, 3)', text)
        self.assertIn("sign_in", goalrun.REDRAW_WORDS)


if __name__ == "__main__":
    unittest.main()
