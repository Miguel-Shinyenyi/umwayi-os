"""G-0136: the goal loop records an open pull request of a task branch that has no publish record.

The set up is that of tests/goal/test_goal_loop_conflict (real git, a real supervisor with fake helpers, GitHub faked at
`goalpr._gh`), without its publish record. Nothing uses the network.
"""

import json
import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal import test_goal_loop_conflict as conflict
from umwayi import goal as gl, goalloop, goalpr, goalrun as gr, kill, logbook

PR, T1 = conflict.PR, conflict.T1
SAID = "with no publish record"
ENDED = "draft pull request attempt ended"
RUN, JOB = 100, 555
LOG = ("=" * 70 + "\nFAIL: test_lines (tests.test_mine.T.test_lines)\n").encode()


class GitHub(conflict.FakeGitHub):
    """Adds the list of one branch and the calls of a failed CI. Any other call raises, so an open, a merge or a mark as
    ready fails the test."""

    def __init__(self, bare, branch):
        super().__init__(bare, branch)
        self.calls = []
        self.mine = [{"number": PR, "headRefName": branch, "isCrossRepository": False}]  # the answer for `--head branch`
        self.mine_raw = None  # (code, bytes) in place of that answer
        self.on_mine = None
        self.attempt = 1

    def __call__(self, argv):
        words = argv[1:]
        self.calls.append(words)
        if words[:2] == ["pr", "list"]:
            if "list" in self.broken:
                return 1, b""
            if "--head" not in words:
                return 0, json.dumps([{"number": PR, "headRefName": self.branch}]).encode()
            assert words[words.index("--head") + 1] == self.branch, words
            if self.on_mine:
                self.on_mine()
            return self.mine_raw or (0, json.dumps(self.mine).encode())
        if words[:2] == ["run", "list"]:
            code, out = super().__call__(argv)
            return code, json.dumps([{**r, "attempt": self.attempt} for r in json.loads(out)]).encode()
        if words[:3] == ["run", "view", "--job"]:
            return 0, LOG
        if words[:2] == ["run", "view"]:
            job = {"name": "test (3.12, shard 1/4)", "databaseId": JOB, "conclusion": "failure"}
            return 0, json.dumps({"jobs": [job]}).encode()
        if words[:2] == ["run", "rerun"]:
            return 0, b""
        return super().__call__(argv)


class Case(conflict.Case):
    recorded = False  # whether umwayi opened the pull request itself

    def setUp(self):
        real = logbook.append

        def append(root, entry):
            if self.recorded or not entry.added.endswith(ENDED):
                return real(root, entry)

        with mock.patch.object(logbook, "append", append), mock.patch.object(conflict, "FakeGitHub", GitHub):
            super().setUp()
        p = mock.patch.object(goalpr, "_origin_on_github", lambda root, repo: True)
        p.start()
        self.addCleanup(p.stop)

    def records(self):
        return [e.checked for e in logbook.read_checked(self.root) if e.added.endswith(ENDED)]

    def said(self):
        return [str(s) for s in self.out + self.err if SAID in str(s)]

    def number(self):
        return goalpr.own_number(self.root, self.goal, T1)


class RecordTests(Case):
    def setUp(self):
        super().setUp()
        self.github.mergeable = "MERGEABLE"

    def test_the_open_pull_request_of_a_task_in_review_is_recorded_with_its_number(self):
        self.assertIsNone(self.number())
        self.assertFalse(gl._published(self.ctx(), self.goal, T1))
        self.assertEqual(self.loop(), 0, self.err)
        self.assertEqual(self.number(), PR)
        self.assertTrue(gl._published(self.ctx(), self.goal, T1))
        self.assertEqual(self.records(), [f"Pull requests asked for: 0. Opened as a draft: 1, number {PR}."])
        self.assertFalse([s for s in self.out + self.err if "Publish waits" in str(s)], self.out)

    def test_it_is_said_in_one_line_and_not_again_by_later_passes_or_a_restarted_loop(self):
        self.loop(passes=3)
        self.loop(passes=2)
        self.assertEqual(len(self.said()), 1, self.out)
        self.assertNotIn("\n", self.said()[0])
        self.assertIn(f"#{PR}", self.said()[0])
        self.assertIn(f"goal {self.goal} task {T1}", self.said()[0])
        named = [s for s in self.out + self.err if f"#{PR}" in str(s)
                 and not str(s).startswith(("CI waits:", "  "))]  # G-0133 lines, and the owner list of G-0256 (Q-0201)
        self.assertEqual(len(named), 1, self.out)
        self.assertEqual(len(self.records()), 1)

    def test_recording_opens_pushes_merges_and_marks_ready_nothing(self):
        main = rs.git(self.bare, "rev-parse", "main")
        local = rs.git(self.root, "rev-parse", "main")
        goalloop._adopt(self.ctx(), goalloop._State())
        self.assertEqual(self.number(), PR)
        self.assertEqual({tuple(c[:2]) for c in self.github.calls}, {("pr", "list")})
        self.loop(passes=3)
        self.assertEqual({tuple(c[:2]) for c in self.github.calls}, {("pr", "list"), ("pr", "view"), ("run", "list")})
        self.assert_nothing_done()
        self.assertEqual(rs.git(self.bare, "rev-parse", "main"), main)
        self.assertEqual(rs.git(self.root, "rev-parse", "main"), local)


class NoRecordTests(Case):
    def setUp(self):
        super().setUp()
        self.github.mergeable = "MERGEABLE"

    def assert_no_record(self, code=0):
        self.assertEqual(self.loop(passes=2), code, self.err)
        self.assertEqual(self.records(), [])
        self.assertIsNone(self.number())
        self.assertEqual(self.said(), [])
        self.assert_unmoved()

    def test_a_fork_pull_request(self):
        self.github.mine[0]["isCrossRepository"] = True
        self.assert_no_record()

    def test_a_pull_request_of_another_branch(self):
        self.github.mine = []  # one is open, but not on the task branch
        self.assert_no_record()
        self.github.mine = [{"number": PR, "headRefName": "umwayi/g-9999-t-01", "isCrossRepository": False}]
        self.assert_no_record()

    def test_an_unreadable_answer(self):
        good = {"number": PR, "headRefName": self.branch, "isCrossRepository": False}
        for raw in ((1, b""), (0, b"not json"), (0, b"{}"), (0, b"\xff"),
                    (0, json.dumps([{**good, "number": "7"}]).encode()),
                    (0, json.dumps([{k: v for k, v in good.items() if k != "isCrossRepository"}]).encode())):
            with self.subTest(raw=raw):
                self.github.mine_raw = raw
                self.assert_no_record()
        self.github.mine_raw, self.github.broken = None, {"list"}
        self.assert_no_record()

    def test_the_kill_switch_on(self):
        kill.turn_on(self.root, self.when)
        self.assert_no_record(code=3)
        goalloop._adopt(self.ctx(), goalloop._State())
        self.assertEqual(self.records(), [])

    def test_the_kill_switch_turned_on_while_github_is_asked(self):
        self.github.on_mine = lambda: kill.turn_on(self.root, self.when)
        goalloop._adopt(self.ctx(), goalloop._State())
        self.assertEqual(self.records(), [])
        self.assertEqual(self.said(), [])


class ConflictRepair:
    def test_a_conflict_with_main_gets_the_main_merge(self):
        self.assertEqual(self.loop(passes=3), 0, self.err)
        new = self.assert_merged_and_pushed()
        self.assertEqual(rs.git(self.bare, "show", f"{new}:lines.txt"), "first\nfrom the task\nfrom main\nlast")
        self.assertEqual(self.order, ["tool", "check passed", "push"])


class FailedCiRepair:
    def test_failed_ci_gets_one_rerun_and_then_a_fix_try(self):
        self.github.mergeable = "MERGEABLE"
        self.github.runs = [("completed", "failure")]
        self.assertEqual(self.loop(), 0, self.err)
        self.assertEqual([c[:3] for c in self.github.calls if c[:2] == ["run", "rerun"]], [["run", "rerun", str(RUN)]])
        self.github.attempt = 2  # the rerun failed too
        with mock.patch.object(gr, "run_fix_try", return_value=gr.Outcome(3, "", "ask", "refused")) as fix:
            self.assertEqual(self.loop(), 0, self.err)
        fix.assert_called_once()
        self.assertEqual(fix.call_args.args[1:], (self.goal, T1))
        self.assertEqual(fix.call_args.kwargs, {"ci_head": self.head})


class FoundConflictTests(ConflictRepair, Case):
    pass


class OpenedConflictTests(ConflictRepair, Case):
    recorded = True


class FoundCiTests(FailedCiRepair, Case):
    pass


class OpenedCiTests(FailedCiRepair, Case):
    recorded = True


if __name__ == "__main__":
    unittest.main()
