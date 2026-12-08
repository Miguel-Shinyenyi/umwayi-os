"""A confined start gives Claude Code its private temporary folder twice: as TMPDIR and as CLAUDE_CODE_TMPDIR.

Measured on the owner's Mac on 2026-12-08 (token test two, control run, no token): under the Seatbelt profile umwayi builds, `claude -p`
failed with `EPERM: operation not permitted, open '/tmp/claude-501'`, because Claude Code writes /tmp/claude-UID whatever TMPDIR says.
With CLAUDE_CODE_TMPDIR set to the private folder it ran and answered `Not logged in`. No helper is started here."""
import unittest
from pathlib import Path

from umwayi import agents


class ClaudeTmpdirTests(unittest.TestCase):
    src = Path(agents.__file__).read_text(encoding="utf-8")

    def test_the_confined_start_sets_both_names_to_the_private_folder(self):
        block = self.src.split('if getattr(self, "confine_tmp", None):', 1)[1].split("if enforced and self.mode != LOGIN", 1)[0]
        self.assertIn('env["TMPDIR"] = self.confine_tmp', block)
        self.assertIn('env["CLAUDE_CODE_TMPDIR"] = self.confine_tmp', block)

    def test_the_name_is_set_in_one_place_only(self):
        self.assertEqual(self.src.count('env["CLAUDE_CODE_TMPDIR"]'), 1)

    def test_the_name_is_not_one_env_keep_may_hide(self):
        self.assertIsNone(agents.keep_problem("CLAUDE_CODE_TMPDIR"))  # a plain name, not a credential


if __name__ == "__main__":
    unittest.main()
