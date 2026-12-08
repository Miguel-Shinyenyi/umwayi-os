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
        self.assertTrue(body.rstrip().endswith("Built-by: umwayi-os goal G-0012 task T-01"))
        self.assertIn("2 of 2 pass", body)
        self.assertIn("Spent: 170 of 300 UU", body)

    def test_the_packet_text_is_one_line_with_no_pipe_or_backtick(self):
        title, body = self.text()
        self.assertNotIn("|", body)
        self.assertNotIn("`marks`", body)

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


if __name__ == "__main__":
    unittest.main()
