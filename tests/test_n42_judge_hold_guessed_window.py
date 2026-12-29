"""N42 (e2e57: u-codex held out 6 hours with no ask, copilot out to 12-31 on a guess while its boot probe showed no limit).

1. E57-10: a refusal note alone, with its first mark ended, holds nobody (`precheck`, `hold_due`); the next ask is the probe.
   The 6 hour hold comes with a SECOND refusal with no return time inside 24 hours (`note_refusal`), once, with the fixed line.
2. E57-11: a return time that nobody stated is at most one day away (`roleseats.set_mark`); a stated time stays as stated.
"""
import tempfile
import unittest

from deploy import judgeprime
from umwayi import limitwindows, roleseats

T0 = 1_800_000_000


class JudgeHold(unittest.TestCase):
    def fixture(self):
        root = tempfile.mkdtemp()
        judgeprime.note_refusal(root, "u-codex", now=T0)
        roleseats.set_mark(root, roleseats.LIMIT_FILE, "names", "u-codex", until=T0 + 3600, now=T0)
        return root

    def test_a_note_with_an_expired_mark_holds_nobody(self):
        root, lines = self.fixture(), []
        later = T0 + 3600 + 5
        self.assertIsNone(judgeprime.precheck(root, ["u-codex"], lines.append, now=later))
        self.assertEqual(judgeprime.hold_due(root, ["u-codex"], lines.append, now=later), set())
        self.assertEqual(lines, [])
        self.assertEqual(roleseats.read_until(root, roleseats.LIMIT_FILE, "names")["u-codex"], T0 + 3600, "no new mark was written")

    def test_the_second_refusal_holds_it_six_hours_once(self):
        root, lines = self.fixture(), []
        later = T0 + 3600 + 5
        self.assertTrue(judgeprime.note_refusal(root, "u-codex", now=later, out=lines.append))
        self.assertEqual(lines, [judgeprime.LINE_HOLD % "u-codex"])
        self.assertEqual(roleseats.read_until(root, roleseats.LIMIT_FILE, "names")["u-codex"], later + judgeprime.HOLD_S)
        self.assertEqual(judgeprime.precheck(root, ["u-codex"], lines.append, now=later + 60), later + judgeprime.HOLD_S)
        after = later + judgeprime.HOLD_S + 1
        self.assertIsNone(judgeprime.precheck(root, ["u-codex"], lines.append, now=after))
        judgeprime.note_refusal(root, "u-codex", now=after, out=lines.append)  # the note was used up: this one is a first refusal
        self.assertEqual(len(lines), 1)

    def test_the_first_refusal_says_nothing_and_a_note_older_than_a_day_is_a_first_refusal(self):
        root, lines = tempfile.mkdtemp(), []
        judgeprime.note_refusal(root, "u-codex", now=T0, out=lines.append)
        judgeprime.note_refusal(root, "u-codex", now=T0 + 25 * 3600, out=lines.append)
        self.assertEqual(lines, [])
        self.assertEqual(roleseats.read_until(root, roleseats.LIMIT_FILE, "names"), {})

    def test_an_agent_asked_again_after_a_note_says_so(self):
        root, lines = self.fixture(), []
        self.assertFalse(judgeprime.asked_again(root, ["u-codex"], lines.append, now=T0 + 60), "the mark still stands")
        self.assertTrue(judgeprime.asked_again(root, ["u-codex"], lines.append, now=T0 + 3700))
        self.assertEqual(lines, ["Panel judge u-codex: asked again after its mark ended (refusal note kept, a second refusal holds it 6 hours)"])
        self.assertFalse(judgeprime.asked_again(tempfile.mkdtemp(), ["u-codex"], lines.append, now=T0))


class GuessedWindow(unittest.TestCase):
    def test_a_guessed_month_window_is_one_day(self):
        root = tempfile.mkdtemp()
        mid = 1_797_292_800 + 14 * 86400  # mid December 2026: the month window is about 17 days
        self.assertGreater(limitwindows.window_s("copilot", mid), 86400)
        roleseats.mark_out(root, "u-copilot", now=mid, window=limitwindows.window_s("copilot", mid))
        self.assertEqual(roleseats.read_until(root, roleseats.LIMIT_FILE, "names")["u-copilot"], mid + 86400)

    def test_a_stated_time_stays_as_stated(self):
        root = tempfile.mkdtemp()
        stated = T0 + 5 * 86400
        roleseats.mark_out(root, "u-copilot", until=stated, now=T0, window=limitwindows.window_s("copilot", T0))
        self.assertEqual(roleseats.read_until(root, roleseats.LIMIT_FILE, "names")["u-copilot"], stated)

    def test_the_five_hour_window_and_the_hour_default_are_not_changed(self):
        root = tempfile.mkdtemp()
        roleseats.mark_out(root, "u-codex", now=T0, window=limitwindows.window_s("codex", T0))
        roleseats.mark_out(root, "u-droid", now=T0)
        got = roleseats.read_until(root, roleseats.LIMIT_FILE, "names")
        self.assertEqual((got["u-codex"], got["u-droid"]), (T0 + 5 * 3600, T0 + 3600))

    def test_the_shared_mark_of_a_pool_tester_is_capped_too(self):
        root = tempfile.mkdtemp()
        mid = 1_797_292_800 + 14 * 86400
        self.assertTrue(roleseats.mark_out_shared(root, "u-copilot", now=mid, window=limitwindows.window_s("copilot", mid)))
        self.assertEqual(roleseats.read_until(root, roleseats.LIMIT_FILE, "names")["u-copilot"], mid + 86400)


if __name__ == "__main__":
    unittest.main()
