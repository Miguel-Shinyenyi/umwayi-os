"""G-0699 (owner, 2026-12-26: umwayi-os must not be limited to do its work): in shadow mode a pull request that changes a file of the
`budget` class (umwayi/units.py) is not handed to the owner. The panel records `merge`, and no notice "goes to you" is sent. Outside shadow
mode the file class still sends it to the owner. The notice came from the shadow recorder, which called `panel.panel_result` with no shadow flag."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import shadow
from tests.test_panel import NAMES, SEED, fake_platforms, line
from umwayi import guardask, panel

SHADOW_GOAL = "# Main goal\n\n## Current module\n\nShadow mode\n"


class ShadowFileClassTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / shadow.RESULTS
        self.said, self.posted = [], []
        self.facts = {"paths": ["umwayi/units.py"], "merged": False, "mergeable": True, "ci_green": True, "diff": "+ one line\n"}
        p = mock.patch.object(shadow, "platforms_of", fake_platforms)
        p.start()
        self.addCleanup(p.stop)

    def run_judge(self, root, agent, prompt):
        nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
        return line(nonce, "accept", ["ok"], "x")

    def judge(self):
        return shadow.judge(self.tmp.name, 573, "claude-code", NAMES, self.file, SEED, run=self.run_judge,
                            gh=lambda root, n: self.facts, out=self.said.append, environ={},
                            post=lambda u, d, h: self.posted.append(d) or 200)

    def test_in_shadow_mode_a_budget_file_does_not_go_to_the_owner(self):
        Path(self.tmp.name, "main-goal.md").write_text(SHADOW_GOAL, encoding="utf-8")
        row = self.judge()
        self.assertEqual(row["panel"], "merge")
        self.assertFalse([d for d in self.posted if b"goes to you" in (d if isinstance(d, bytes) else str(d).encode())])

    def test_outside_shadow_mode_the_file_class_still_holds_it(self):
        row = self.judge()
        self.assertEqual((row["panel"], row["word"]), ("owner", "budget"))

    def test_in_shadow_mode_the_line_has_only_the_panel_decision(self):
        # Q-1852, Q-1793: "the owner has not merged it. NO match." gated nothing in shadow mode
        Path(self.tmp.name, "main-goal.md").write_text(SHADOW_GOAL, encoding="utf-8")
        self.judge()
        said = [x for x in self.said if x.startswith("Shadow: pull request #573")]
        self.assertEqual(len(said), 1, self.said)
        self.assertTrue(said[0].endswith("the panel says merge (agree)."), said)
        self.assertNotIn("NO match", said[0])  # old code: ...; the owner has not merged it. NO match. Nothing was merged.

    def test_outside_shadow_mode_the_compare_line_stays(self):
        self.judge()
        said = [x for x in self.said if x.startswith("Shadow: pull request #573")]
        self.assertIn("the owner has not merged it", said[0])

    def test_a_guard_ask_for_a_budget_file_is_not_a_guard_in_shadow_mode(self):
        self.assertEqual(guardask.is_guarded(self.tmp.name, "umwayi/units.py"), "budget")
        Path(self.tmp.name, "main-goal.md").write_text(SHADOW_GOAL, encoding="utf-8")
        self.assertIsNone(guardask.is_guarded(self.tmp.name, "umwayi/units.py"))


if __name__ == "__main__":
    unittest.main()
