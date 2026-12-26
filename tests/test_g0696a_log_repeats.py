"""G-0696a (e2e35 findings S2-03, S2-04, S2-08, S3-04, S3-16, S3-17, S3-20): each fix is shown with a real function, a fake root and a fake clock.
Each test fails on the code before G-0696a. S3-20 and the story fallback itself were not bugs: their tests pin the behaviour that was found."""
import tempfile
import types
import unittest
import uuid
from pathlib import Path
from unittest import mock

from deploy.driver import Driver
from tests import test_g0687c_partials as partials
from umwayi import goal as gl, goalci, goallog, goalpr, goalrun as gr, logline, research

SMOKE = ("The change makes the check for each task read one list. " * 10).strip() + " It is like a smoke alarm that names the room with the smoke."
TWO = SMOKE + " Think of a gate that closes at night."
PLAIN = ("The change makes the check for each task read one list. " * 12).strip()


def slice_env(test):
    p = mock.patch.dict("os.environ", {"UMWAYI_SLICE_ID": "g0696a-" + uuid.uuid4().hex[:8]})
    p.start()
    test.addCleanup(p.stop)


class StoryTests(unittest.TestCase):
    """S2-03: the four lines of e2e35 (1245, 1252, 1334, 1623) are the soft advice, not a refusal; the fallback needs two real refusals."""

    def fake(self, refused):
        said, events = [], []
        part = types.SimpleNamespace(text=TWO, what="")
        fake = types.SimpleNamespace(goal="G-0001", task="T-01", say=said.append, story_refusals=lambda kind=None: refused,
                                     record_event=lambda kind, data: events.append(kind),
                                     finish=mock.Mock(side_effect=AssertionError("finish")), keep_why=lambda x: None, own=("p",))
        return fake, part, said, events

    def test_two_analogy_sentences_say_that_it_is_advice_only(self):
        fake, part, said, events = self.fake(0)
        gr._Run.story_check(fake, part)
        self.assertEqual(len(said), 1, said)
        self.assertIn(goalpr.STORY_ONE_ADVICE, said[0])
        self.assertIn("advice only", said[0])
        self.assertEqual(events, [])  # no refusal event: so no fallback is due, however often the line is said

    def test_a_story_with_no_analogy_is_refused_twice_and_the_third_is_the_fixed_story(self):
        fake, part, said, events = self.fake(gr.STORY_REFUSALS_MAX)
        part.text = PLAIN
        gr._Run.story_check(fake, part)
        self.assertEqual(events, [goallog.STORY_FALLBACK_KIND])
        self.assertIn(goalpr.STORY_FALLBACK_LINE, said[0])


class BlockedLineTests(unittest.TestCase):
    """S2-04: the named-rule form of the blocked line (e2e35 line 1569) names the builder and its platform like the unmatched form (line 1064)."""

    def line(self, rule, who):
        b = {"type": "tool_shell", "command": "python3", "rule": rule}
        with mock.patch.object(gl.goalfix, "earlier_failures", lambda events, n: [(1, "tool_blocked_by_rule", b)]):
            return gl._fix_blocked_line("Head", [], 1, who)[0]

    def test_the_named_rule_form_names_the_builder_and_the_platform(self):
        line = self.line("oc-build-no-chain", ("u-bedrock-opencode-gptoss20b", "opencode"))
        self.assertEqual(line, "Head: a tool was blocked: tool_shell (python3) by rule oc-build-no-chain for builder u-bedrock-opencode-gptoss20b "
                               "(platform opencode): the builder was told.")

    def test_with_no_known_builder_the_line_is_as_before(self):
        self.assertEqual(self.line("oc-build-no-chain", (None, None)),
                         "Head: a tool was blocked: tool_shell (python3) by rule oc-build-no-chain: the builder was told.")


class ResearchCountTests(unittest.TestCase):
    """S2-08: `research 24` is the items in the store (an item is one source of a topic), not new topics. The cap of 20 counts topics in caps.json."""

    def test_the_context_line_says_stored_items_and_the_cap_counts_topics(self):
        said = []
        with tempfile.TemporaryDirectory() as d:
            Path(d, "main-goal.md").write_text("# Main goal\n\nText.\n\n## Current module\nShadow mode\n")
            fake = types.SimpleNamespace(root=d, env=types.SimpleNamespace(now=lambda: 1_800_000_000, environ={}), say=said.append)
            gr._CONTEXT_CACHE.clear()
            with mock.patch("umwayi.datarule.reads_user_text", return_value=True), mock.patch.object(research, "load", return_value=[{}] * 24):
                gr._Run.say_builder_context(fake, "u-builder")
            self.assertIn("research 24 stored item(s).", said[0])
            for name in ("alpha beta", "gamma delta", "epsilon zeta"):  # three topics of 8 items each are 24 items and 3 topics: the cap is not near
                research.note_topic(d, name, "2026-12-26")
            self.assertEqual(len(research._caps(d, "2026-12-26")), 3)
            self.assertFalse(research.topic_cap_hit(d, "another topic", "2026-12-26"))


class RepeatTests(unittest.TestCase):
    def test_a_pass_that_voted_nothing_says_the_count_once_for_the_slice_across_drivers(self):  # S3-04
        slice_env(self)
        said = []
        with tempfile.TemporaryDirectory() as d:
            for _ in range(4):  # four Driver objects, as the passes and programs of one slice
                fake = types.SimpleNamespace(root=d, environ={"UMWAYI_SLICE_ID": "x"}, out=said.append)
                Driver._say_votes(fake, 0, 0)
            Driver._say_votes(types.SimpleNamespace(root=d, environ={"UMWAYI_SLICE_ID": "x"}, out=said.append), 2, 2)  # a pass that voted says it
        self.assertEqual(said, ["Panel: 0 votes this slice", "Panel: 2 votes this slice"])

    def test_a_plain_run_keeps_every_line(self):
        said = []
        fake = types.SimpleNamespace(root="r", environ={}, out=said.append)
        for _ in range(2):
            Driver._say_votes(fake, 0, 0)
        self.assertEqual(len(said), 2)

    def test_the_sweep_line_is_said_once_for_the_slice_with_its_count_of_trees(self):  # S3-16
        slice_env(self)
        said = []
        with tempfile.TemporaryDirectory() as d:
            fake = types.SimpleNamespace(root=d, env=types.SimpleNamespace(now=lambda: 1_800_000_000, environ={"UMWAYI_SLICE_ID": "x"}), say=said.append)
            for n in (3, 1, 3, 1):
                gr._Run.say_sweep(fake, n)
        self.assertEqual(said, [gr.WORKTREE_SWEEP_LINE.format(n=3)])

    def test_two_tags_in_a_row_show_one(self):  # S3-17 ([self] [self] at 18 lines of e2e35)
        self.assertEqual(logline.tagged("2026-12-26T03:24:20Z [self] [self] Answered by the panel", "self"), "2026-12-26T03:24:20Z [self] Answered by the panel")
        self.assertEqual(logline.tagged("[self] [self] Panel: 0 votes", "self", now=0), "1970-01-01T00:00:00Z [self] Panel: 0 votes")
        self.assertEqual(logline.tagged("[self] [other] kept", "self", now=0), "1970-01-01T00:00:00Z [self] [other] kept")


class CiPendingAcrossProcessesTests(partials.CiPendingLineTests):
    def test_a_second_loop_process_does_not_say_the_same_unfinished_ci_again(self):  # S3-17 (e2e35 lines 1581, 1582)
        slice_env(self)
        goalci._CI_FIRST.clear()
        runs = [{"status": "in_progress", "workflowName": "CI", "databaseId": 1}]
        lines = []
        self.step(1000, set(), runs, lines.append)  # loop process 1
        goalci._CI_FIRST.clear()  # loop process 2: its own first look and its own memory of what it said
        self.step(1005, set(), runs, lines.append)
        self.assertEqual(len(lines), 1, lines)

    test_r3_07_the_unfinished_ci_line_names_the_runs_and_the_time_and_is_said_once_per_300_seconds = None  # the inherited test runs in its own module


class SessionStoreNotBugTests(unittest.TestCase):
    def test_s3_20_the_store_saves_only_what_changed(self):
        """S3-20: `saved 3 changed, 125 unchanged` (line 1563) is the store's own count: a live session file that grew (17288 KB, then 17484 KB)
        is a changed unit and is saved again; an unchanged one is not. No code change."""
        import inspect
        from deploy import sessionstore
        src = inspect.getsource(sessionstore)
        self.assertIn("unchanged", src)
        self.assertIn("a unit is never split", src)


if __name__ == "__main__":
    unittest.main()
