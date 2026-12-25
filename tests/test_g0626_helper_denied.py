"""G-0626: an exit 0 run with no commit whose output says the write was denied is a refusal for the owner, not 'no change'. Fakes only."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from umwayi import agents, goalpacket as gp, goalrun, goalstate as gs, goalwhy, needsyou

COPILOT = "I couldn't edit or commit a.txt: both the patch and shell write were denied because interactive approval isn't available."
CURLY = COPILOT.replace("'", "’")


class Ended(Exception):
    pass


class Fake:
    def bench_denied_builder(self):  # G-0679c: the bench is tested in test_g0679c_close
        pass

    def __init__(self, root, code, lines):
        self.root, self.goal, self.task = root, "G-0001", "T-01"
        reader = SimpleNamespace(tail=lines[-8:], out=lines[-40:], err_tail=[])
        self._last_run = {"builder": (120, SimpleNamespace(code=code, reader=reader))}
        self.env = SimpleNamespace(when=lambda: "2026-12-25T00:00:00Z")
        self.said, self.cause = [], None

    def builder_now(self):
        return "copilot-builder"

    def say(self, text):
        self.said.append(text)

    def keep_why(self, lines):
        return goalrun._Run.keep_why(self, lines)

    def finish(self, cause, **kw):
        self.cause = cause
        raise Ended(cause)


class Detector(unittest.TestCase):
    def test_real_copilot_sentence(self):
        self.assertTrue(gp.helper_denied([COPILOT]))
        self.assertTrue(gp.helper_denied([CURLY]))

    def test_each_phrase(self):
        for w in ("Permission denied", "not permitted here", "approval is not available", "interactive approval needed"):
            self.assertTrue(gp.helper_denied(["x", w]), w)

    def test_normal_text_is_not_denied(self):
        self.assertFalse(gp.helper_denied(["I looked at a.txt and found nothing to change.", "Done."]))
        self.assertFalse(gp.helper_denied([]))
        self.assertFalse(gp.helper_denied(None))


class Run(unittest.TestCase):
    def setUp(self):
        # `goalrun._exit_class_of` reads the module wide last route (`agents._LAST_ROUTE`): an earlier test of the same process (test_g0449 leaves
        # `limit=True`) made this run read as a usage limit and end with no denial (seen in a CI shard after the shards were reassigned).
        saved = dict(agents._LAST_ROUTE)
        agents._LAST_ROUTE.clear()
        self.addCleanup(lambda: (agents._LAST_ROUTE.clear(), agents._LAST_ROUTE.update(saved)))

    def go(self, code, lines):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            gs.goal_dir(root, "G-0001", create=True)
            fake = Fake(root, code, lines)
            try:
                goalrun._Run.note_helper_denied(fake)
            except Ended:
                pass
            p = goalwhy.path(root, fake.goal, fake.task)
            return fake, (p.read_text() if p.exists() else "")

    def test_copilot_sentence_ends_as_helper_denied(self):
        fake, why = self.go(0, ["working", COPILOT])
        self.assertEqual(fake.cause, "helper_denied")
        self.assertIn("the CLI was not allowed to write: it needs an allow flag (owner decision)", fake.said[0])
        self.assertIn("the CLI was not allowed to write: it needs an allow flag (owner decision)", why)

    def test_no_change_without_denial_reads_as_before(self):
        fake, why = self.go(0, ["I checked a.txt. Nothing to change."])
        self.assertIsNone(fake.cause)
        self.assertEqual(fake.said, [])
        self.assertEqual(why, "")

    def test_nonzero_exit_is_not_this(self):
        fake, _ = self.go(1, [COPILOT])
        self.assertIsNone(fake.cause)

    def test_cause_goes_to_owner_list_not_to_a_guess(self):
        self.assertEqual(gp.reason_for("helper_denied"), ("needs owner", "config"))
        self.assertEqual(needsyou.who("helper_denied"), needsyou.OWNER)
        self.assertIn("helper_denied", needsyou.needs_owner_causes())


if __name__ == "__main__":
    unittest.main()
