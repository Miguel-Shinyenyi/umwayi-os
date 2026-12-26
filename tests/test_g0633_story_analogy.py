"""G-0633 (owner, 2026-12-25): analogies are back in the story of a PR body. A story needs 100 words and one analogy sentence.
Owner, 2026-12-26 (G-0687i): reversed in part. A usable story with no analogy is now REFUSED (`story_refusal`, held for a fix try by
`goalrun`); the soft line is only left for two analogy sentences (`story_advice`). Fakes only."""
import unittest

from tests.test_goalpr import TextTests
from umwayi import goalpr, goalrun
from tools import pr_story

STORY = TextTests.STORY


class StoryAnalogyTests(unittest.TestCase):
    def test_a_story_with_an_analogy_passes_without_advice(self):
        text = STORY.replace("A train halts", "Think of a train that halts", 1)
        self.assertIsNotNone(goalpr.story_of(text))
        self.assertEqual(goalpr.story_marker(text), "think of")
        self.assertIsNone(goalpr.story_refusal(text))

    def test_every_marker_is_accepted(self):
        for marker in goalpr.STORY_MARKERS:
            text = STORY.replace("The riders", f"The riders, {marker} a thing, ", 1)
            self.assertIsNotNone(goalpr.story_of(text), marker)
            self.assertIsNone(goalpr.story_refusal(text), marker)

    def test_a_story_without_an_analogy_is_refused_with_one_fixed_line(self):
        # the owner reversed the soft behaviour on 2026-12-26: it was used and got a soft line before
        plain = " ".join(["The change adds a plain reason to every stopped task."] * 12)
        self.assertIsNone(goalpr.story_marker(plain))
        self.assertIsNotNone(goalpr.story_of(plain))
        self.assertEqual(goalpr.story_refusal(plain), goalpr.STORY_REFUSAL)
        self.assertEqual(goalpr.STORY_REFUSAL.count("\n"), 0)

    def test_no_line_when_there_is_no_usable_story(self):
        # G-0688b (owner, 2026-12-26): no story, a short one or a non-text is refused with the short line; a story over the limits is not
        # refused here (`story_of` gives the fixed story for it). No advice for any of them.
        for bad in (None, "", "Too short.", 7):
            self.assertEqual(goalpr.story_refusal(bad), goalpr.STORY_SHORT_REFUSAL)
        self.assertIsNone(goalpr.story_refusal("word " * 2000))
        for bad in (None, "", "Too short.", "word " * 2000, 7):
            self.assertIsNone(goalpr.story_advice(bad))

    def test_the_story_prompt_asks_for_one_analogy(self):
        self.assertIn("exactly one analogy sentence", goalrun._STATUS_FORMAT)
        self.assertIn("It is like", goalrun._STATUS_FORMAT)
        self.assertNotIn("No comparisons", goalrun._STATUS_FORMAT)

    def test_ci_story_check_has_no_marker_ban(self):
        body = "## Story\n\n" + " ".join(["Think of a mailbox that now says why it is closed."] * 15) + "\n\nOwner stop: no\n"
        failures, _w = pr_story.check("pull_request", body)
        self.assertEqual(failures, [])


if __name__ == "__main__":
    unittest.main()
