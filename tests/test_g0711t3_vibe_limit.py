"""G-0711c T3 (E38-48, e2e38 15:20:21): u-vibe exit 2, "limit words: yes", "refused by agent run (limit)" was then told as `silent ask, cause sign_in`.
The silent ask line says usage_limit when the run named limit words."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import judgelog, shadow
from tests.test_g0706b_panel_fixes import Planted, VIBE


class SilentAskCause(Planted):
    def silent_line(self, note, reply=""):
        out = []
        jl = judgelog.JudgeLog(out.append, inner=lambda root, agent, prompt: reply)
        prompt = "Judge the plan of goal G-0001.\nNonce: abcd1234abcd1234"
        with mock.patch.object(shadow, "last_outcome", lambda: note):
            jl.run(Path(self.root), VIBE, prompt)
        return [x for x in out if x.startswith("Panel judge u-vibe: silent ask, cause ")], out

    def test_a_refusal_for_the_limit_is_usage_limit_not_sign_in(self):
        said, out = self.silent_line({"exit": 2, "klass": "refused", "words": "limit", "why": "ran", "tail": ["Agent u-vibe exited with code 1"]})
        self.assertEqual(len(said), 1, out)
        self.assertRegex(said[0], r"cause usage_limit,")

    def test_limit_words_in_the_helper_lines_of_a_failed_run_are_usage_limit(self):
        said, out = self.silent_line({"exit": 2, "klass": "refused", "words": "other", "why": "ran", "tail": ["Error: usage limit reached, resets in 3 hours"]})
        self.assertRegex(said[0], r"cause usage_limit,")

    def test_a_real_sign_in_refusal_stays_sign_in(self):
        said, out = self.silent_line({"exit": 2, "klass": "refused", "words": "login", "why": "ran", "tail": ["not logged in"]})
        self.assertRegex(said[0], r"cause sign_in,")


if __name__ == "__main__":
    unittest.main()
