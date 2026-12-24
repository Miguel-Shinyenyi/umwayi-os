"""G-0127: when `merge_open` ends with `conflict`, the goal loop starts one fix try that merges main by hand.

The set up is that of tests/goal/test_goal_loop_conflict.py: real git, a bare `origin`, the real supervisor with a fake
helper, the repo's own merge tool, a real unittest module as the task's check and a faked GitHub. The task and main change
the same line, so `merge_open` says `conflict`.
"""

import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal import test_goal_loop_conflict as lc
from umwayi import goalloop, goallog, goalpush, goalrun as gr, goalstate as gs, kill

T1 = lc.T1
RESOLVED = "first, changed by both\nfrom the task\nlast\n"
BROKEN = "first, changed by both\nlast\n"  # no marker, but the task's line is gone: the task's check fails
GOAL_YES = """  - id: goal-yes
    title: goals may start helpers
    text: Allowed.
    verdict: yes
"""


def builder(text=RESOLVED, extra=()):
    steps = [] if text is None else [{"write": "lines.txt", "text": text}]
    return {"steps": steps + list(extra) + [{"exit": 0}], "spend": 6}


class TryCase(lc.Case):
    ours = "first, changed by the task\nfrom the task\nlast\n"
    theirs = {"lines.txt": "first, changed by main\nlast\n"}

    def run_loop(self, scripts=(), passes=1):
        """A new loop (a restart) with these helper scripts. Returns (exit code, helpers started)."""
        code = goalloop.run_loop(self.ctx(scripts), self.goal, 1, passes, lambda s: None)
        return code, self.children.started()

    def events(self):
        return goallog.read(gs.events_path(self.root, self.goal, T1).read_bytes())[0]

    def merge_results(self):
        return [e["data"]["result"] for e in self.events() if e["kind"] == goallog.MAIN_MERGE_KIND]

    def tries(self):
        return [e["data"]["result"] for e in self.events() if e["kind"] == "fix_try"]

    def assert_still_in_review(self):
        t = gs.read_task(self.root, self.goal, T1)
        self.assertEqual((t["state"], t["tip"]), ("in review", self.reviewed))


class PassedTryTests(TryCase):
    def test_a_conflict_starts_exactly_one_try_on_the_task_branch_with_no_row_before_it_ends(self):
        seen = []
        real = gr.run_merge_try

        def run(env, goal, task, head, *a):
            seen.append((goal, task, head, len(self.rows())))
            spawn = env.spawn

            def watched(argv, cwd, environ):
                tree = argv[argv.index("--workdir") + 1]
                seen.append((rs.git(tree, "rev-parse", "--abbrev-ref", "HEAD"), len(self.rows())))
                return spawn(argv, cwd, environ)

            env.spawn = watched
            return real(env, goal, task, head, *a)

        with mock.patch.object(gr, "run_merge_try", run):
            _code, started = self.run_loop([builder()], passes=3)
        self.assertEqual(started, 1, self.err)
        self.assertEqual(seen, [(self.goal, T1, self.head, 0), (self.branch, 0)])
        self.assertEqual(self.rows(), [])

    def test_the_branch_gets_a_merge_of_main_that_the_builder_resolved_by_hand(self):
        self.run_loop([builder()])
        new = self.assert_merged_and_pushed()  # parents: the old head and main
        self.assertEqual(rs.git(self.bare, "show", f"{new}:lines.txt"), RESOLVED.rstrip("\n"))
        self.assertEqual(self.merge_results(), ["try", "pushed"])
        self.assertEqual(self.tries(), ["passed"])
        self.assert_still_in_review()
        self.assertEqual(rs.git(self.tree, "status", "--porcelain", "--untracked-files=all"), "")

    def test_a_builder_that_commits_the_merge_itself_passes_too(self):
        self.run_loop([builder(extra=[{"git": ["add", "-A"]}, {"git": ["commit", "-q", "--no-edit"]}])])
        self.assert_merged_and_pushed()

    def test_the_task_checks_run_on_the_merge_before_a_push_with_no_force(self):
        seen = []
        real_git, real_check = goalpush._git, goalpush._check_merge

        def check(root, when, goal, task, path, new):
            seen.append(("check", new, len(rs.git(path, "rev-parse", f"{new}^@").split())))
            return real_check(root, when, goal, task, path, new)

        def git(argv, **kw):
            if "push" in argv:
                seen.append(("push", list(argv)))
            return real_git(argv, **kw)

        with mock.patch.object(goalpush, "_check_merge", check), mock.patch.object(goalpush, "_git", git):
            self.run_loop([builder()])
        new = self.github.head()
        self.assertEqual([s[0] for s in seen], ["check", "push"])
        self.assertEqual(seen[0][1:], (new, 2))
        argv = seen[1][1]
        self.assertEqual(argv[-1], f"{new}:refs/heads/{self.branch}")
        self.assertFalse([w for w in argv if w.startswith(("--force", "+")) or w == "-f"], argv)
        self.assertEqual(self.order, ["tool", "check passed", "push"])


class FailedTryTests(TryCase):
    def assert_one_ask_and_nothing_pushed(self, scripts):
        _code, started = self.run_loop(scripts, passes=3)
        self.assertEqual(started, 1, self.err)
        _code, again = self.run_loop([builder()], passes=2)  # a restarted loop
        self.assertEqual(again, 0)
        self.assertNotIn("push", self.order)
        self.assertEqual(self.github.head(), self.head)
        self.assertEqual([(r.kind, r.status) for r in self.rows()], [("decision", "open")])
        self.assertEqual(self.merge_results(), ["try", "asked"])
        self.assertEqual(self.tries(), ["failed"])
        self.assert_still_in_review()
        self.assertEqual(rs.git(self.tree, "status", "--porcelain", "--untracked-files=all"), "")

    def test_a_builder_that_resolves_nothing(self):
        self.assert_one_ask_and_nothing_pushed([builder(None)])
        self.assertEqual(rs.git(self.root, "rev-parse", self.branch), self.head)

    def test_a_builder_that_fails(self):
        self.assert_one_ask_and_nothing_pushed([{"steps": [{"exit": 2}], "spend": 1}])
        self.assertEqual(rs.git(self.root, "rev-parse", self.branch), self.head)

    def test_a_check_that_does_not_pass_on_the_merge(self):
        self.assert_one_ask_and_nothing_pushed([builder(BROKEN)])
        self.assertIn("check failed", self.order)

    def test_a_change_to_a_file_that_had_no_conflict(self):
        extra = [{"write": "tests/test_mine.py", "text": "import unittest\n"}, {"git": ["add", "-A"]}]
        self.assert_one_ask_and_nothing_pushed([builder(extra=extra)])
        self.assertEqual(rs.git(self.root, "rev-parse", self.branch), self.head)

    def test_a_loop_that_ended_during_its_try_asks_once_and_starts_no_second_try(self):
        goalloop._merge_record(self.ctx(), self.goal, T1, "try", lc.PR, self.head)
        _code, started = self.run_loop([builder()], passes=3)
        self.assertEqual(started, 0)
        self.assertEqual(len(self.rows()), 1)
        self.assert_unmoved()


class TestFileConflictTests(TryCase):
    ours = "first\nfrom the task\nlast\n"
    theirs = {"tests/test_mine.py": lc.MINE.replace("import pathlib, unittest", "import unittest, pathlib")}

    def setUp(self):
        super().setUp()
        # the task branch changes the same line of its test, so the test file is in conflict
        rs.git(self.root, "worktree", "add", "-q", self.tree, self.branch)
        self.write(self.tree, "tests/test_mine.py", lc.MINE.replace("import pathlib, unittest", "import pathlib, unittest, os"))
        rs.git(self.tree, "commit", "-q", "-am", "the task's test")
        rs.git(self.root, "worktree", "remove", self.tree)
        rs.git(self.root, "push", "-q", "origin", self.branch)
        self.head = rs.git(self.root, "rev-parse", self.branch)

    def test_a_test_file_in_conflict_starts_no_helper_and_asks_once(self):
        _code, started = self.run_loop([builder()], passes=3)
        self.assertEqual(started, 0)
        self.assert_unmoved()
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(self.tries(), [])
        self.assert_still_in_review()


class OtherWordTests(TryCase):
    def test_other_refusal_words_ask_the_owner_and_start_no_try(self):
        for word in ("conflict_check", "conflict_no_check", "merge_failed", "no_tool"):
            with self.subTest(word=word), mock.patch.object(goalpush, "merge_open", return_value=word), \
                    mock.patch.object(goalloop, "_merge_done", return_value=[]), \
                    mock.patch.object(gr, "run_merge_try") as run:
                _code, started = self.run_loop([builder()])
                self.assertEqual((started, run.call_count), (0, 0))
                self.assertEqual(len(self.rows()), 1)
        self.assert_unmoved()


class GateTests(TryCase):
    def test_the_kill_switch_means_no_helper_and_no_push(self):
        kill.turn_on(self.root, self.when)
        code, started = self.run_loop([builder()], passes=2)
        self.assertEqual((code, started), (3, 0))
        self.assert_nothing_done()

    def test_the_kill_switch_turned_on_after_the_conflict_means_no_helper_no_push_and_no_row(self):
        real = goalpush.merge_open

        def merge(*a, **kw):
            word = real(*a, **kw)
            kill.turn_on(self.root, self.when)
            return word

        with mock.patch.object(goalpush, "merge_open", merge):
            code, started = self.run_loop([builder()], passes=2)
        self.assertEqual((code, started), (3, 0))
        self.assert_unmoved()
        self.assertEqual(self.rows(), [])

    def test_no_yes_for_goal_start_means_no_helper_and_no_push(self):
        path = self.root / "rules.yaml"
        text = path.read_text(encoding="utf-8")
        self.assertIn(GOAL_YES, text)
        path.write_text(text.replace(GOAL_YES, GOAL_YES.replace("verdict: yes", "verdict: ask")), encoding="utf-8")
        _code, started = self.run_loop([builder()], passes=3)
        self.assertEqual(started, 0)
        self.assert_unmoved()
        self.assertEqual(len(self.rows()), 1)  # the conflict still stands, so the owner is asked
        self.assertEqual(self.tries(), [])
        self.assert_still_in_review()

    def test_a_build_of_another_task_does_not_make_the_try_wait(self):  # G-0568: shared run lock and the task's own lock
        other = self.approved(1)
        gs.change_state(self.root, other, T1, "running", "start", when=self.when, now=self.clock(), role="builder",
                        agent="claude-build", cap_uu=5, base="a" * 40)
        with gr.run_lock(self.root, shared=True), gs.task_lock(self.root, other, T1):
            goalloop._conflict(self.ctx([builder()]), goalloop._State())
        self.assertEqual(self.children.started(), 1)
        self.assert_merged_and_pushed()

    def test_a_holder_of_the_root_alone_makes_the_try_wait(self):
        st = goalloop._State()
        with gr.run_lock(self.root):
            for _ in range(2):
                goalloop._conflict(self.ctx([builder()]), st)
                self.assertEqual(self.children.started(), 0)
        self.assertEqual(self.order, [])
        self.assertEqual(self.rows(), [])
        goalloop._conflict(self.ctx([builder()]), st)  # the holder is gone: the same loop tries now
        self.assertEqual(self.children.started(), 1)
        self.assert_merged_and_pushed()


if __name__ == "__main__":
    unittest.main()
