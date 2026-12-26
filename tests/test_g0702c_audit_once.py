"""G-0702c (E36-06, E36-37, E36-38): the Audit head is said once while its numbers stand; the gaps tail is its own line.

e2e36 07:25:02 to :05 said `Audit: done 8, partial 13 (...)` three times; only `Gaps queued: Q-M0306.`, `Q-M0307 (9 held back by the cap)` and
`none (9 held back by the cap)` differed. The memo gated the whole text, so each tail change printed the whole line again."""
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from umwayi import auditor, goalloop, saidmemo

HEAD = "Audit: done 8, partial 13 (G-M0065, G-M0071 and 11 more), idle 1, blocked with cause 14."


class AuditHead(unittest.TestCase):
    def run_audits(self, texts, now=1000):
        said = []
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".umwayi" / "goals").mkdir(parents=True)
            for i, text in enumerate(texts):
                ctx = types.SimpleNamespace(root=root, when="2026-12-26", say=lambda *a: said.append(a[0]), now=now + i)
                with mock.patch.object(goalloop, "_runnable_goal_count", lambda c: 1), \
                        mock.patch.dict(os.environ, {saidmemo.ENV_RUN: "slice-1"}), \
                        mock.patch.object(auditor, "audit", lambda r, w, say=None, _t=text, **k: say(_t)):
                    goalloop._audit(ctx, types.SimpleNamespace(said=set()))  # a fresh lane state, as three passes of two lanes
        return said

    def test_three_calls_with_changing_gap_tails_say_the_head_once(self):
        said = self.run_audits([HEAD + " Gaps queued: Q-M0306.", HEAD + " Gaps queued: Q-M0307 (9 held back by the cap).",
                                HEAD + " Gaps queued: none (9 held back by the cap)."])
        self.assertEqual(sum(s.startswith("Audit: done 8, partial 13") for s in said), 1, said)  # old code: 3
        self.assertEqual(said, [HEAD + " Gaps queued: Q-M0306.", "Audit: gaps queued: Q-M0307 (9 held back by the cap)."])

    def test_a_changed_head_is_said_again(self):
        said = self.run_audits([HEAD + " Gaps queued: none.", HEAD.replace("done 8", "done 9") + " Gaps queued: none."])
        self.assertEqual(len(said), 2, said)

    def test_the_same_gap_ids_are_not_said_twice(self):
        said = self.run_audits([HEAD + " Gaps queued: none.", HEAD + " Gaps queued: Q-M0307.", HEAD + " Gaps queued: Q-M0307 (2 held back by the cap)."])
        self.assertEqual([s for s in said if "Q-M0307" in s], ["Audit: gaps queued: Q-M0307."], said)


if __name__ == "__main__":
    unittest.main()
