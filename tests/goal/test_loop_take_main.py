"""G-0084 T-01: the goal loop fast-forwards the root's clean `main` to `origin/main` before it starts a task
(umwayi/goalsync.py, umwayi/goalloop.py).

`origin` is a real bare repo on this computer and git is the real one. The supervisor, the publish and GitHub are the
fakes of the loop tests.
"""

import inspect
import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal import test_goal_loop as loop_tests
from umwayi import goalgit as gg
from umwayi import goalpush
from umwayi import goalrun as gr
from umwayi import goalsync, guidance, kill

GH = "/usr/local/bin/gh"


class TakeCase(loop_tests.LoopCase):
    def setUp(self):
        super().setUp()
        self.goal = self.g_ready(1)
        rs.git(self.root, "add", "-A")
        rs.git(self.root, "commit", "-q", "-m", "the root is clean")
        self.bare = self.root.parent / "origin.git"
        self.other = self.root.parent / "other"

    def add_origin(self):
        rs.git(self.root.parent, "init", "-q", "--bare", "-b", "main", str(self.bare))
        rs.git(self.root, "remote", "add", "origin", str(self.bare))
        rs.git(self.root, "push", "-q", "origin", "main")
        rs.git(self.root.parent, "clone", "-q", str(self.bare), str(self.other))

    def move_origin(self, name="theirs.txt"):
        (self.other / name).write_text("theirs\n", encoding="utf-8")
        rs.git(self.other, "add", name)
        rs.git(self.other, "commit", "-q", "-m", "theirs")
        rs.git(self.other, "push", "-q", "origin", "main")
        return rs.git(self.other, "rev-parse", "HEAD")

    def behind(self):
        """An origin that is one commit ahead of what the root has ever seen."""
        self.add_origin()
        return self.move_origin()

    def sha(self, ref="main"):
        return rs.git(self.root, "rev-parse", ref)

    def spied(self, after=None):
        """Every git list started through the runner of goalgit, as (argv, home). `after(argv)` runs after each one."""
        calls = []
        real = gg._spawn

        def spawn(argv, home=False, **kw):
            calls.append((list(argv), home))
            answer = real(argv, home=home, **kw)
            if after:
                after(argv)
            return answer
        return calls, mock.patch.object(gg, "_spawn", spawn)

    def take(self, after=None):
        calls, patch = self.spied(after)
        with patch:
            taken = goalsync.take_main(self.root)
        return taken, calls

    def assert_no_fetch_no_merge(self, calls, read_only_fetch=False):
        # G-0687b (R2-26): the loop may run `goalsync.refresh_origin` while a run holds the lock: ONE fetch of the remote-tracking
        # ref of main alone (rate limited by REFRESH_MIN_S, G-0688b). Never a merge, never a fetch of anything else.
        for argv, home in calls:
            if read_only_fetch and "fetch" in argv:
                self.assertEqual(argv[argv.index("fetch") + 1:][-2:], ["origin", "refs/heads/main:refs/remotes/origin/main"])
                continue
            self.assertNotIn("fetch", argv)
            self.assertNotIn("merge", argv)
            self.assertFalse(home)
        self.assertNotIn("merge", [a for argv, _ in calls for a in argv])

    def assert_kept(self, taken, why):
        self.assertFalse(taken.moved)
        self.assertEqual(taken.line, f"main was not updated: {why}.")


class MoveTests(TakeCase):
    def test_the_loop_moves_a_clean_main_to_origin_main_before_the_task_starts(self):
        new = self.behind()
        self.assertNotEqual(self.sha(), new)
        seen = []
        real = self.fake_supervise

        def supervise(env, goal):
            seen.append(self.sha())
            return real(env, goal)
        with mock.patch.object(self, "fake_supervise", supervise):
            self.assertEqual(self.loop(self.goal, passes=1), 0, self.err)
        self.assertEqual(seen, [new])
        self.assertEqual(self.sha("origin/main"), new)
        self.assertTrue((self.root / "theirs.txt").is_file())
        self.assertIn(f"Loop: before goal {self.goal} task T-01, main was fast-forwarded to origin/main.", self.text())

    def test_the_guard_runs_again_after_a_move_and_can_hold_the_task(self):
        self.behind()
        ok = guidance.guard(self.root, None)
        with mock.patch.object(guidance, "guard", side_effect=[ok, guidance.AskFirst("a pinned source changed")]):
            self.assertEqual(self.loop(self.goal, passes=1), 3)
        self.assertEqual(self.started, [])

    def test_a_main_that_already_holds_origin_main_says_so(self):
        self.add_origin()
        old = self.sha()
        taken, _ = self.take()
        self.assert_kept(taken, "it already holds every commit of origin/main")
        self.assertEqual(self.sha(), old)


class HeldBackTests(TakeCase):
    def held(self, why):
        old, seen = self.sha(), self.sha("origin/main")
        taken, calls = self.take()
        self.assert_kept(taken, why)
        self.assert_no_fetch_no_merge(calls)
        self.assertEqual((self.sha(), self.sha("origin/main")), (old, seen))

    def test_a_changed_file_gets_no_fetch_and_no_merge(self):
        self.behind()
        (self.root / "README.md").write_text("changed\n", encoding="utf-8")
        self.held("the root has a changed or untracked file")

    def test_an_untracked_file_gets_no_fetch_and_no_merge(self):
        self.behind()
        (self.root / "new.txt").write_text("new\n", encoding="utf-8")
        self.held("the root has a changed or untracked file")

    def test_another_branch_gets_no_fetch_and_no_merge(self):
        self.behind()
        rs.git(self.root, "switch", "-q", "-c", "side")
        self.held("the root is not on the branch main")

    def test_a_detached_head_gets_no_fetch_and_no_merge(self):
        self.behind()
        rs.git(self.root, "switch", "-q", "--detach")
        self.held("the root is not on the branch main")

    def test_the_loop_prints_why_and_still_goes_on_to_the_task(self):
        self.behind()
        old = self.sha()
        (self.root / "README.md").write_text("changed\n", encoding="utf-8")
        self.loop(self.goal, passes=1)
        self.assertIn(f"before goal {self.goal} task T-01, main was not updated: the root has a changed", self.text())
        self.assertEqual(self.sha(), old)
        self.assertEqual(self.started, [(self.goal, "T-01")])

    def test_a_goal_run_that_is_going_gets_no_fetch_and_no_merge(self):
        self.behind()
        with gr.run_lock(self.root):
            self.held("a goal run is going")

    def test_the_loop_says_that_a_goal_run_is_going(self):
        self.behind()
        old = self.sha()
        calls, patch = self.spied()
        with patch, gr.run_lock(self.root):
            self.loop(self.goal, passes=1)
        self.assertIn("main was not updated: a goal run is going.", self.text())
        self.assert_no_fetch_no_merge(calls, read_only_fetch=True)
        self.assertEqual(self.sha(), old)

    def test_the_kill_switch_gets_no_fetch_and_no_merge(self):
        self.behind()
        kill.turn_on(self.root, self.when)
        self.held("the kill switch is on or cannot be read")

    def test_the_loop_with_the_kill_switch_on_says_why_and_runs_no_fetch_or_merge(self):
        self.behind()
        old = self.sha()
        kill.turn_on(self.root, self.when)
        calls, patch = self.spied()
        with patch:
            self.assertEqual(self.loop(self.goal, passes=1), 3)
        self.assertIn("The goal loop of", self.text())
        self.assert_no_fetch_no_merge(calls)
        self.assertEqual(self.sha(), old)

    def test_a_kill_switch_turned_on_during_the_fetch_stops_the_merge(self):
        self.behind()
        old = self.sha()
        taken, calls = self.take(lambda argv: "fetch" in argv and kill.turn_on(self.root, self.when))
        self.assert_kept(taken, "the kill switch is on or cannot be read")
        self.assertFalse([a for a, _ in calls if "merge" in a])
        self.assertEqual(self.sha(), old)

    def test_a_branch_changed_during_the_fetch_stops_the_merge(self):
        self.behind()
        old = self.sha()
        taken, calls = self.take(lambda argv: "fetch" in argv and rs.git(self.root, "switch", "-q", "-c", "side"))
        self.assert_kept(taken, "the root is not on the branch main")
        self.assertFalse([a for a, _ in calls if "merge" in a])
        self.assertEqual((self.sha(), self.sha("side")), (old, old))


class RefusedTests(TakeCase):
    def test_a_fetch_that_git_refuses_leaves_main_and_says_why(self):
        self.behind()
        old = self.sha()
        rs.git(self.root, "remote", "set-url", "origin", str(self.root.parent / "nothing.git"))
        taken, calls = self.take()
        self.assert_kept(taken, "git refused the fetch of origin, or it failed")
        self.assertFalse([a for a, _ in calls if "merge" in a])
        self.assertEqual(self.sha(), old)

    def test_a_rewritten_origin_main_is_not_forced(self):
        self.add_origin()
        old = self.sha()
        rs.git(self.other, "commit", "-q", "--amend", "-m", "rewritten")
        rs.git(self.other, "push", "-q", "--force", "origin", "main")
        taken, _ = self.take()
        self.assert_kept(taken, "git refused the fetch of origin, or it failed")
        self.assertEqual((self.sha(), self.sha("origin/main")), (old, old))

    def test_a_diverged_main_stays_unchanged_and_says_why(self):
        self.behind()
        (self.root / "mine.txt").write_text("mine\n", encoding="utf-8")
        rs.git(self.root, "add", "mine.txt")
        rs.git(self.root, "commit", "-q", "-m", "mine")
        old = self.sha()
        taken, _ = self.take()
        self.assert_kept(taken, "git refused the fast-forward to origin/main (has main diverged from it?)")
        self.assertEqual(self.sha(), old)
        self.assertEqual(rs.git(self.root, "status", "--porcelain"), "")

    def test_an_ignored_file_of_the_owner_is_not_written_over(self):
        self.add_origin()
        old = self.sha()
        (self.other / "queue.md").write_text("theirs\n", encoding="utf-8")
        rs.git(self.other, "add", "-f", "queue.md")
        rs.git(self.other, "commit", "-q", "-m", "theirs")
        rs.git(self.other, "push", "-q", "origin", "main")
        (self.root / "queue.md").write_text("mine\n", encoding="utf-8")
        taken, _ = self.take()
        self.assertFalse(taken.moved)
        self.assertEqual(self.sha(), old)
        self.assertEqual((self.root / "queue.md").read_text(encoding="utf-8"), "mine\n")

    def test_git_that_cannot_run_is_a_line_and_not_an_error(self):
        with mock.patch.object(gg, "_spawn", side_effect=gg.GitError("git could not be started")):
            self.assert_kept(goalsync.take_main(self.root), "git or the run lock could not be used")


class ListTests(TakeCase):
    def test_a_root_with_no_origin_main_gets_no_fetch(self):
        rs.git(self.root.parent, "init", "-q", "--bare", "-b", "main", str(self.bare))
        rs.git(self.root, "remote", "add", "origin", str(self.bare))  # a remote, and nothing was ever fetched
        taken, calls = self.take()
        self.assert_kept(taken, "the root has no origin/main")
        self.assert_no_fetch_no_merge(calls)

    def test_the_only_merge_is_ff_only_and_there_is_no_reset_or_force(self):
        self.behind()
        taken, calls = self.take()
        self.assertTrue(taken.moved)
        merges = [a for a, _ in calls if "merge" in a]
        self.assertEqual(len(merges), 1)
        self.assertEqual(merges[0][merges[0].index("merge") + 1], "--ff-only")
        for argv, _ in calls:
            self.assertFalse({"reset", "--force", "-f", "pull", "rebase", "checkout", "push"} & set(argv), argv)
            self.assertFalse([w for w in argv if w.startswith("+")], argv)
        source = inspect.getsource(goalsync)
        self.assertEqual(source.count('"merge"'), 1)
        self.assertIn('("merge", "--ff-only",', source)
        for word in ('"reset"', "--force", '"-f"', '"+'):
            self.assertNotIn(word, source)

    def test_only_the_fetch_gets_home_and_the_gh_credential_helper(self):
        self.behind()
        with mock.patch.object(goalpush, "_gh_path", lambda: GH):
            taken, calls = self.take()
        self.assertTrue(taken.moved)
        fetches = [(a, home) for a, home in calls if "fetch" in a]
        self.assertEqual(len(fetches), 1)
        argv, home = fetches[0]
        self.assertTrue(home)
        self.assertEqual(tuple(argv[1:5]), goalpush.credential_args(GH))
        for argv, home in calls:
            if "fetch" not in argv:
                self.assertFalse(home, argv)
                self.assertFalse([w for w in argv if "credential" in w], argv)


if __name__ == "__main__":
    unittest.main()
