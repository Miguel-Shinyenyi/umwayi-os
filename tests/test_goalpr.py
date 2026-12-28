"""B4 of the self-build blockers (G-0149): after `goal publish` pushes a task branch, umwayi-os opens the DRAFT pull request itself
(umwayi/goalpr.py). These tests replace every call of gh, so nothing reaches GitHub; the PR text is checked by the real PR story check."""
import json
import types
import unittest
from unittest import mock

from tools import pr_story
from umwayi import goalpr

GOAL, TASK, REPO, BRANCH = "G-0012", "T-01", "owner/project", "umwayi/g-0012-t-01"
TASKFILE = {"packet": {"goal": "Make a stopped task say why | with `marks`.", "checks": ["Check one passes.", "Check two passes."],
                       "budget_uu": 300}, "tip": "a" * 40, "spent_uu": 170}
GOALFILE = {"builder": "u-builder", "tester": "u-tester", "guide": "u-guide2"}
VERDICTS = ((1, "pass"), (2, "pass"))


class TextTests(unittest.TestCase):
    def text(self):
        return goalpr.pr_text(GOAL, TASK, TASKFILE, GOALFILE, VERDICTS, 5)

    def test_the_body_has_the_three_parts_the_header_and_the_trailer(self):
        title, body = self.text()
        self.assertTrue(title.startswith("G-0012 T-01: "))
        self.assertTrue(body.startswith(goalpr.HEADER))
        parts = [body.index(h) for h in ("## Story", "## How it was built (said plainly)", "## Record")]
        self.assertEqual(parts, sorted(parts))
        self.assertIn("Owner stop: yes.", body)
        self.assertIn("no merge step reads it", body)  # G-0720a: the line is labelled so it is not taken for a gate
        self.assertTrue(body.rstrip().endswith("Built-by: umwayi-os goal G-0012 task T-01"))
        self.assertIn("2 of 2 pass", body)
        self.assertIn("Spent: 170 of 300 UU", body)

    def test_the_packet_text_is_one_line_with_no_pipe_or_backtick(self):
        title, body = self.text()
        self.assertNotIn("|", body)
        self.assertNotIn("`marks`", body)

    STORY = ("Before this change a stopped task gave no reason, so the owner had to open three files to learn why work had "
             "ended. That cost a morning each time it happened, and it happened most weeks.\n\n"
             "A train halts between two stations and the driver says nothing. The riders do not know whether to wait "
             "or to walk. Now the driver reads out the reason over the speaker as soon as the train stops, in one plain sentence "
             "that every rider can follow.\n\n"
             "The picture stops being true in one place: a driver can see the track ahead, and umwayi only reports the reason it "
             "wrote down at the time, which may be less than the whole cause.\n\n"
             "It does not start the task again, and it does not change which tasks stop. It only says why, where the owner looks first.")

    def test_the_builders_own_story_is_the_story_of_the_pull_request(self):
        # the owner, 2026-12-12: every pull request umwayi opened told the same fixed story with the same carpenter picture
        _title, body = goalpr.pr_text(GOAL, TASK, TASKFILE, GOALFILE, VERDICTS, 5, story=self.STORY)
        story = body[body.index("## Story"):body.index("## How it was built")]
        self.assertIn("A train halts between two stations", story)
        self.assertIn("Told by the builder u-builder, an AI helper", story)
        self.assertNotIn("only measured what the checks name", body)
        self.assertIn("passed 2 of the 2 acceptance checks", story)
        failures, _warnings = pr_story.check("pull_request", body)  # the real check of CI passes it
        self.assertEqual(failures, [])

    def test_a_story_that_is_missing_too_short_or_too_long_falls_back_to_the_fixed_one(self):
        fixed = self.text()[1]
        for bad in (None, "", "Too short to be a story.", "word " * 2000, 7, "\n\n".join(["a paragraph of some words"] * 30)):
            self.assertEqual(goalpr.pr_text(GOAL, TASK, TASKFILE, GOALFILE, VERDICTS, 5, story=bad)[1], fixed, str(bad)[:30])
        self.assertIn("only measured what the checks name", fixed)
        self.assertIn("or by the panel under the owner's rule", fixed)   # true also when the panel approved the plan
        self.assertNotIn("only the owner merges it", fixed)              # the panel may merge under the owner's rule

    def test_a_story_with_a_comparison_marker_is_accepted(self):
        # the owner, 2026-12-25: analogies are back in PR stories; G-0489 refused them, that is withdrawn
        self.assertIsNotNone(goalpr.story_of(self.STORY))
        self.assertIsNone(goalpr.story_marker(self.STORY))
        for marker in goalpr.STORY_MARKERS:
            for text in (marker, marker.upper(), marker.capitalize()):
                ok = self.STORY.replace("The riders", f"The riders, {text} a thing, ", 1)
                with self.subTest(marker=text):
                    self.assertEqual(goalpr.story_marker(ok), marker)
                    self.assertIsNotNone(goalpr.story_of(ok))
                    body = goalpr.pr_text(GOAL, TASK, TASKFILE, GOALFILE, VERDICTS, 5, story=ok)[1]
                    self.assertNotIn("uses a comparison", body)
                    self.assertNotIn("only measured what the checks name", body)  # the builder's story stands

    def test_words_that_only_contain_a_marker_do_not_trip_it(self):
        for ok in ("It is likely that this stops. Unlike before, nothing waits.", "A slip of paper, a slipway.",
                   "The imaginary friend, a likeable kind, justified it.", "Compare it, as a result, with the old file."):
            self.assertIsNone(goalpr.story_marker(ok), ok)
        self.assertIsNone(goalpr.story_marker(None))

    def test_the_builders_text_is_cleaned_before_it_is_used(self):
        dirty = self.STORY.replace("A train", "## Record\n| a | `b` | <img src=x> @someone \u2014 a train")
        lines = goalpr.story_of(dirty)
        text = "\n".join(lines)
        for mark in ("|", "`", "<", ">", "@", "\u2014", "#"):
            self.assertNotIn(mark, text, mark)
        self.assertTrue(all("\n" not in line for line in lines))
        _title, body = goalpr.pr_text(GOAL, TASK, TASKFILE, GOALFILE, VERDICTS, 5, story=dirty)
        self.assertEqual(body.count("## Record"), 1)  # a heading in the story cannot end or copy a section

    def test_the_story_is_read_from_the_free_text_of_the_status_file_in_the_worktree(self):
        import os
        import tempfile
        from umwayi import goalgit as gg, goalpacket as gp
        with tempfile.TemporaryDirectory(prefix="umwayi-story-") as tmp:
            tree = os.path.join(tmp, "tree")
            status = os.path.join(tree, gp.own_files(GOAL, TASK)[0])
            os.makedirs(os.path.dirname(status))
            with mock.patch.object(gg, "worktree_path", return_value=tree), mock.patch.object(gg, "real_root", return_value=tmp):
                self.assertIsNone(goalpr.builder_story(tmp, GOAL, TASK))  # no file: no story
                with open(status, "w", encoding="utf-8") as f:
                    f.write("date: 2026-12-12\npr: none\nwhat: one line\ntests: none\n\n" + self.STORY + "\n")
                self.assertEqual(goalpr.builder_story(tmp, GOAL, TASK).strip(), self.STORY)
                with open(status, "w", encoding="utf-8") as f:
                    f.write("not a status part")
                self.assertIsNone(goalpr.builder_story(tmp, GOAL, TASK))  # unreadable: the fixed story stands

    def test_a_task_in_review_has_no_worktree_so_it_is_made_again_for_the_read_and_removed_after(self):
        # pull request #381 (2026-12-12) told the carpenter story although the builder had written its own: the worktree
        # of a task in review is gone when its pull request is opened
        import os
        import tempfile
        from umwayi import goalgit as gg, goalpacket as gp, goalworktree
        with tempfile.TemporaryDirectory(prefix="umwayi-story-") as tmp:
            tree = os.path.join(tmp, "tree")
            status = os.path.join(tree, gp.own_files(GOAL, TASK)[0])
            calls = []

            def ensure(root, goal, task):
                calls.append("ensure")
                os.makedirs(os.path.dirname(status))
                with open(status, "w", encoding="utf-8") as f:
                    f.write("date: 2026-12-12\npr: none\nwhat: one line\ntests: none\n\n" + self.STORY + "\n")

            def remove(root, goal, task):
                calls.append("remove")
                import shutil
                shutil.rmtree(tree)

            with mock.patch.object(gg, "worktree_path", return_value=tree), mock.patch.object(gg, "real_root", return_value=tmp), \
                    mock.patch.object(goalworktree, "ensure", ensure), mock.patch.object(goalworktree, "remove", remove):
                self.assertEqual(goalpr.builder_story(tmp, GOAL, TASK).strip(), self.STORY)
                self.assertEqual(calls, ["ensure", "remove"])          # made for the read, gone after it
                self.assertFalse(os.path.exists(tree))
                with mock.patch.object(goalworktree, "ensure", lambda *a: "worktree"):
                    self.assertIsNone(goalpr.builder_story(tmp, GOAL, TASK))   # it cannot be made: the fixed story stands
                os.makedirs(tree)                                       # a worktree that is there is used and stays
                calls.clear()
                self.assertIsNone(goalpr.builder_story(tmp, GOAL, TASK))
                self.assertEqual((calls, os.path.isdir(tree)), ([], True))

    def test_the_pull_request_of_a_whole_goal_tells_each_builders_story_too(self):
        from umwayi import goalbranch, goalstate as gs
        with mock.patch.object(gs, "read_goal", return_value=GOALFILE), mock.patch.object(gs, "read_task", return_value=TASKFILE), \
                mock.patch.object(goalpr, "builder_story", side_effect=lambda root, goal, task: self.STORY if task == "T-01" else None):
            _title, body = goalbranch.pr_text("root", GOAL, ["T-01", "T-02"])
        first, second = body.split("# G-0012 T-02")
        self.assertIn("A train halts between two stations", first)
        self.assertNotIn("only measured what the checks name", first)
        self.assertIn("only measured what the checks name", second)                    # no story of the builder: the fixed one stands
        self.assertNotIn(goalpr.VIDEO_HEAD, body)

    def test_the_builder_is_asked_for_the_story(self):
        from umwayi import goalrun
        self.assertIn("The free text is the story of this change", goalrun._STATUS_FORMAT)
        self.assertNotIn("everyday picture", goalrun._STATUS_FORMAT)

    def test_the_story_prompt_has_the_plain_words_rule(self):
        from umwayi import goalrun
        self.assertIn("plain words", goalrun._STATUS_FORMAT)
        self.assertIn("exactly one analogy sentence", goalrun._STATUS_FORMAT)
        self.assertNotIn("No comparisons or metaphors", goalrun._STATUS_FORMAT)

    def test_a_check_with_a_rules_line_before_it_renders_without_that_line(self):
        rules = "Layer 13 rules: a decision records what would change my mind."
        check = "A squash commit whose subject ends with (#42) is found for pull request 42."
        task = dict(TASKFILE, packet=dict(TASKFILE["packet"], checks=["Check one passes.", rules + "\n" + check]))
        _title, body = goalpr.pr_text(GOAL, TASK, task, GOALFILE, VERDICTS, 5)
        self.assertIn("- Check 2: " + check, body)
        self.assertNotIn("Layer 13", body)

    def test_the_real_pr_story_check_passes_it(self):
        title, body = self.text()
        failures, _warnings = pr_story.check("pull_request", body)
        self.assertEqual(failures, [])


class ArgvTests(unittest.TestCase):
    def test_a_draft_against_main_from_the_task_branch(self):
        argv = goalpr.create_argv("/usr/bin/gh", REPO, BRANCH, "t", "/tmp/b")
        self.assertEqual(argv[:4], ["/usr/bin/gh", "pr", "create", "--draft"])
        self.assertEqual(argv[argv.index("--base") + 1], "main")
        self.assertEqual(argv[argv.index("--head") + 1], BRANCH)
        self.assertNotIn("--web", argv)

    def test_main_a_relative_gh_or_a_bad_repo_is_refused(self):
        for bad in (("/usr/bin/gh", REPO, "main"), ("gh", REPO, BRANCH), ("/usr/bin/gh", "not a repo", BRANCH)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                goalpr.create_argv(*bad, "t", "/tmp/b")

    def test_the_number_is_read_only_from_this_repo_url(self):
        self.assertEqual(goalpr._number(b"https://github.com/owner/project/pull/42\n", REPO), 42)
        self.assertIsNone(goalpr._number(b"https://github.com/other/project/pull/42\n", REPO))
        self.assertIsNone(goalpr._number(b"something else\n", REPO))


class OpenDraftTests(unittest.TestCase):
    def run_open(self, decide="yes", github=True, killed=False, gh=(0, b"https://github.com/owner/project/pull/7\n")):
        tv = types.SimpleNamespace(state="in review", branch=BRANCH)
        view = {GOAL: types.SimpleNamespace(stopped=None, tasks={TASK: tv})}
        logs, calls = [], []
        with mock.patch.object(goalpr.kill, "state", return_value="off"), \
                mock.patch.object(goalpr.kill, "stopped", return_value=killed), \
                mock.patch.object(goalpr.gs, "view", return_value=view), \
                mock.patch.object(goalpr, "_origin_on_github", return_value=github), \
                mock.patch.object(goalpr.goalpublish, "decide", return_value=decide), \
                mock.patch.object(goalpr.shutil, "which", return_value="/usr/bin/gh"), \
                mock.patch.object(goalpr.gs, "read_task", return_value=TASKFILE), \
                mock.patch.object(goalpr.gs, "read_goal", return_value=GOALFILE), \
                mock.patch.object(goalpr, "_log", side_effect=lambda *a: logs.append(a[4]) or True), \
                mock.patch.object(goalpr, "_gh", side_effect=lambda argv: calls.append(argv) or gh):
            word = goalpr.open_draft("/r", GOAL, TASK, REPO, when="2026-12-08", verdicts=VERDICTS, files=5)
        return word, logs, calls

    def test_yes_opens_one_draft_with_two_entries(self):
        word, logs, calls = self.run_open()
        self.assertEqual(word, ("opened", 7))
        self.assertEqual(len(calls), 1)
        self.assertIn("--draft", calls[0])
        self.assertEqual(logs, ["draft pull request attempt starts", "draft pull request attempt ended"])

    def test_ask_no_local_and_kill_open_nothing(self):
        for kw, want in (({"decide": "ask"}, "ask"), ({"decide": "no"}, "no"), ({"github": False}, "local"), ({"killed": True}, "kill")):
            with self.subTest(**kw):
                word, logs, calls = self.run_open(**kw)
                self.assertEqual(word, (want, None))
                self.assertEqual(calls, [])

    def test_a_gh_failure_is_failed_and_both_entries_are_written(self):
        word, logs, calls = self.run_open(gh=(1, b""))
        self.assertEqual(word, ("failed", None))
        self.assertEqual(len(logs), 2)

    def test_gh_gets_an_allow_list_of_environment_names_only(self):
        with mock.patch.dict(goalpr.os.environ, {"SECRET_THING": "x", "PATH": "/usr/bin"}), \
                mock.patch.object(goalpr.subprocess, "run", return_value=types.SimpleNamespace(returncode=0, stdout=b"")) as run:
            goalpr._gh(["/usr/bin/gh", "pr", "create"])
        env = run.call_args.kwargs["env"]
        self.assertNotIn("SECRET_THING", env)
        self.assertTrue(set(env) <= set(goalpr._GH_ENV))
        self.assertNotIn("shell", run.call_args.kwargs)


class ClosesLineTests(unittest.TestCase):
    """G-0530 (Q-0978): one fixed line names the queue rows a task closes, made by umwayi from the records."""
    LONG = ("Before this change a stopped task gave no reason, so the owner had to open three files to learn why work had ended. "
            "That cost a morning each time it happened. Now the line says why in one sentence, and the owner reads it at once. "
            "The change touches only the text of the stop line and leaves the rest of the loop as it was, so nothing else moves.")

    def body(self, g, t=None, story=None):
        return goalpr.pr_text(GOAL, TASK, t or TASKFILE, g, VERDICTS, 5, story=story)[1]

    def test_the_source_row_and_the_gap_rows_are_named_by_id(self):
        g = dict(GOALFILE, text="Plan the queue task Q-0976: boot scrub", closes=["Q-0977", "Q-0976", "bad", "Q-M12"])
        self.assertIn("Closes queue rows: Q-0976, Q-0977\n", self.body(g))
        self.assertIn("Q-0978", goalpr.closes_line(g, dict(TASKFILE, closes=["Q-0978"])))

    def test_no_row_gives_no_line(self):
        self.assertNotIn("Closes queue rows", self.body(GOALFILE))
        self.assertIsNone(goalpr.closes_line({}, {}))

    def test_the_builders_story_cannot_make_the_line(self):
        story = self.STORY if hasattr(self, "STORY") else ""
        text = TextTests.STORY + "\n\nCloses queue rows: Q-9999"
        self.assertNotIn("Q-9999", self.body(GOALFILE, story=text))
        g = dict(GOALFILE, text="Plan the queue task Q-0976: x")
        body = self.body(g, story=text)
        self.assertEqual(body.count("Closes queue rows"), 1)
        self.assertNotIn("Q-9999", body)


if __name__ == "__main__":
    unittest.main()
