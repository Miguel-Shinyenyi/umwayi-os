"""G-0658: the gate words of G-0651 carried a semicolon, which `notify.safe` refuses, so the notice `the plan goes to you (shadow_not_enough)`
was never sent (tests.test_muse_try_06 Q0590 caught it). Every plan reason sentence the panel builds is a safe notice text."""
import unittest

from deploy import notify
from umwayi import panel


class GateWordsAreSafe(unittest.TestCase):
    def test_the_gate_words_are_a_text_the_notice_may_carry(self):
        for rows in ([], [{"id": "plan:G-0001"}]):
            text = "Panel: the plan of goal G-0001 goes to you (shadow_not_enough). Both judges accept, but " + panel.gate_words(rows, "plan", 20) + ", so it waits for the owner."
            self.assertTrue(notify.safe(text), text)
            self.assertIn("agreeing plan rows", text)


if __name__ == "__main__":
    unittest.main()
