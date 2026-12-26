"""G-0687i (owner decision, chat, 2026-12-26): a builder's story with no analogy is REFUSED. This reverses the soft behaviour of the owner's
2026-12-25 withdrawal (G-0633). The build ends as `failed (outcome)` with the cause `status_file_invalid` and one fixed error line, so the
next try is a fresh builder that is shown that line (fix cap bounds it); no pull request is opened with a made-up story. The real
supervisor runs with fake helpers (the pattern of test_g0592_status_part_guard); the story functions are pure."""
import unittest

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, T1
from umwayi import goaldocs, goallog, goalpr, goalrun

HEAD = "date: 2026-11-13\npr: none\nwhat: one line\ntests: none\n\n"
PLAIN = " ".join(["The change adds a plain reason to every stopped task so that the owner can read it."] * 9)
SMOKE = "Before, a stopped task said nothing about why. It is like a smoke alarm that says which room has the smoke. " + PLAIN


class PureTests(unittest.TestCase):
    def test_no_marker_in_a_usable_story_is_refused_and_a_marker_passes(self):
        self.assertEqual(goalpr.story_refusal(PLAIN), goalpr.STORY_REFUSAL)
        self.assertIsNone(goalpr.story_refusal(SMOKE))

    def test_the_refusal_names_the_rule_and_gives_an_example_in_one_ascii_line(self):
        line = goalpr.STORY_REFUSAL
        for word in ("analogy", "required", "It is like", "Think of", "Imagine"):
            self.assertIn(word, line)
        self.assertTrue(all(32 <= ord(c) < 127 for c in line) and len(line) <= 200)
        self.assertTrue(goallog.error_line(goalrun._part_error_line("docs-parts/status-log/G-0001-T-01.md", line)))

    def test_a_short_or_missing_story_is_refused_with_the_short_line(self):
        # G-0688b (owner, 2026-12-26): a story under 100 words, or none, is refused too; one that is too long is not (story_of gives the fixed one)
        for bad in (None, "", "Short story."):
            self.assertEqual(goalpr.story_refusal(bad), goalpr.STORY_SHORT_REFUSAL)
        self.assertIsNone(goalpr.story_refusal("word " * 2000))

    def test_everyday_phrasing_of_real_pr_bodies_is_a_marker(self):
        for text in ("It is like a smoke alarm that says which room has the smoke.", "It works just like a doorbell.",
                     "Much like a mailbox, it keeps the note.", "It acts like a referee.", "It behaves like a gate.",
                     "It works the way a thermostat does.", "Picture an empty shelf."):
            self.assertIsNotNone(goalpr.story_marker(text), text)

    def test_a_word_that_only_contains_a_marker_is_not_a_marker(self):
        for text in ("It is likely that this stops.", "A slipway, a likeable kind.", "The way about it, then.", "Justlike nothing."):
            self.assertIsNone(goalpr.story_marker(text), text)

    def test_two_analogy_sentences_are_advised_against_and_one_or_zero_are_not(self):
        two = SMOKE + " Think of a gate that closes at night."
        self.assertEqual(goalpr.story_advice(two), goalpr.STORY_ONE_ADVICE)
        self.assertIsNone(goalpr.story_advice(SMOKE))
        self.assertIsNone(goalpr.story_refusal(two))  # soft: never refused


class RunTests(FixCase):
    def run_with(self, free):
        goal = self.approved(n=1)
        out = self.run_task(goal, T1, [{"steps": rs.builder_steps(status=HEAD + free + "\n"), "spend": 2}, {"steps": rs.tester_steps(), "spend": 1},
                                       {"steps": rs.check_steps(), "spend": 1}])
        return goal, out

    def test_a_build_with_a_story_with_no_analogy_is_failed_with_the_story_line(self):
        goal, out = self.run_with(PLAIN)
        self.assertEqual((out.state, out.reason, out.word), ("failed", "outcome", "story_no_analogy"), out)  # G-0688b: its own cause word
        said = "\n".join(self.out)
        self.assertIn(goalpr.STORY_REFUSAL, said)
        self.assertIn("fix try with a fresh builder", said)
        errors = [e["data"].get("error") for e in self.events(goal) if e["kind"] == "state" and e["data"].get("error")]
        self.assertTrue(errors and goalpr.STORY_REFUSAL in errors[-1], errors)

    def test_a_build_with_one_analogy_goes_to_review(self):
        _goal, out = self.run_with(SMOKE)
        self.assertEqual((out.state, out.reason), ("in review", "checked"), out)
        self.assertNotIn("status part was missing", "\n".join(self.out))  # the helper's own part was read

    def test_a_short_story_is_refused_too(self):  # G-0688b: was "goes to review as before"
        _goal, out = self.run_with("A short note, no more.")
        self.assertEqual((out.state, out.word), ("failed", "story_no_analogy"), out)

    def test_two_analogy_sentences_go_to_review_with_one_soft_line(self):
        _goal, out = self.run_with(SMOKE + " Think of a gate that closes at night.")
        self.assertEqual(out.state, "in review", out)
        self.assertIn(goalpr.STORY_ONE_ADVICE, "\n".join(self.out))


if __name__ == "__main__":
    unittest.main()
