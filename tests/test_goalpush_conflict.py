"""G-0069 T-02: when the merge tool asks on a conflict and both sides only add lines, publish keeps both sides, runs the
task's own check and pushes. Otherwise it pushes nothing and asks. `origin` is a local bare repo, the merge tool is a stub
file that exits 3 and the check is a real unittest module in the task's worktree, so nothing here uses the network."""
import os
import sys
import unittest
from unittest import mock

from umwayi import goalconflict, goalgit as gg, goalpacket as gp, goalpr, goalpush, goalstate as gs, kill
from tests.test_goalpublish_cmd import Cmd
from tests.test_goalpush import BRANCH, GOAL, REF, TASK, WHEN

ORIGIN_MAIN = "refs/remotes/origin/main"
BASE = "first\nlast\n"
OURS = "first\nfrom the task\nlast\n"
THEIRS = "first\nfrom main\nlast\n"
BOTH = "first\nfrom the task\nfrom main\nlast\n"
CHECK = "python3 -m unittest tests.test_mine passes"
# the task's own check: both added lines are there, and it leaves a mark outside the worktree that it ran
MINE = """import pathlib, unittest


class T(unittest.TestCase):
    def test_both(self):
        pathlib.Path({mark!r}).write_text("ran")
        text = pathlib.Path("lines.txt").read_text()
        self.assertIn("from the task", text)
        self.assertIn("from main", text)
        self.assertNotIn("<<<<", text)
"""


class Conflict(Cmd):
    base, ours, theirs = BASE, OURS, THEIRS
    checks = (CHECK,)
    test_text = MINE

    def setUp(self):
        super().setUp()
        self.mark = self.root.parent / "check-ran"
        self.write("tools/__init__.py", "")
        self.write("tools/merge_main.py", "raise SystemExit(3)\n")
        self.write("tests/__init__.py", "")
        self.write("tests/test_mine.py", self.test_text.format(mark=str(self.mark)))
        self.write("lines.txt", self.base)
        self.save("the base")
        start = self.git(self.root, "rev-parse", "HEAD")
        self.change(self.theirs)
        self.save("on main")
        self.main = self.git(self.root, "rev-parse", "HEAD")
        self.git(self.root, "update-ref", ORIGIN_MAIN, self.main)
        self.git(self.root, "update-ref", REF, start)
        os.mkdir(gg.worktree_root_of(gg.real_root(self.root)), 0o700)
        self.worktree = gg.worktree_path(gg.real_root(self.root), GOAL, TASK)
        self.git(self.root, "worktree", "add", "--quiet", self.worktree, BRANCH)
        self.change(self.ours, self.worktree)
        self.git(self.worktree, "commit", "--quiet", "-am", "the task")
        self.tip = self.git(self.root, "rev-parse", REF)
        self.write_task()
        self.prs = []
        patcher = mock.patch.object(goalpr, "open_draft", lambda *a, **kw: self.prs.append(a) or ("local", None))
        patcher.start()
        self.addCleanup(patcher.stop)
        # Q-0542: the publish step runs the root's own merge tool, not the stub file above, so the tool call is a
        # double that exits 3, as the stub did before; what follows (goalconflict) is what these tests judge
        patcher = mock.patch.object(goalpush, "_merge_tool", lambda worktree, environ: 3)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.calls = self.spy()

    def write(self, name, text, top=None):
        path = os.path.join(str(top or self.root), name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)

    def change(self, text, top=None):
        if text is None:
            os.unlink(os.path.join(str(top or self.root), "lines.txt"))
        else:
            self.write("lines.txt", text, top)

    def save(self, message):
        self.git(self.root, "add", "--all", "--", "tools", "tests")
        self.git(self.root, "add", "--all", "--", "lines.txt")
        self.git(self.root, "commit", "--quiet", "-m", message)

    def write_task(self):
        packet = gp.Packet(TASK, "Add one line to the list.", (), tuple(self.checks), {}, 30, "model", "low",
                           ("lines.txt",), 100)
        gs.goal_dir(self.root, GOAL, create=True)
        gs.write_task(self.root, GOAL, TASK, {
            "version": 1, "id": TASK, "state": "in review", "reason": "checked", "seq": 2, "dropped": False,
            "packet": packet.to_dict(), "sha256": packet.sha256(), "approval": None, "base": None, "branch": BRANCH,
            "tip": self.tip, "commit": None, "spent_uu": 0})

    def in_worktree(self, name="lines.txt"):
        with open(os.path.join(self.worktree, name), encoding="utf-8") as f:
            return f.read()

    def run_publish(self):
        self.in_review()
        return self.publish()

    def assert_untouched(self):
        """Nothing pushed, no pull request, the branch at the reviewed tip, the worktree clean with no merge open."""
        self.assertEqual(self.pushes(self.calls), [])
        self.assertEqual(self.refs(), "")
        self.assertEqual(self.prs, [])
        self.assertEqual(self.git(self.root, "rev-parse", REF), self.tip)
        self.assertEqual(self.git(self.worktree, "status", "--porcelain", "--untracked-files=all"), "")
        self.assertEqual(self.in_worktree(), self.ours)

    def assert_asks(self, word):
        code, out, err = self.run_publish()
        self.assertEqual(code, 3, err)
        self.assertTrue(err.startswith("Ask me first"), err)
        self.assertIn(f"({word})", err)
        self.assertNotIn("pushed branch", out)
        self.assert_untouched()

    def entry_words(self):
        return [e.added.split(": ", 1)[1] for e in self.entries()]


class AddOnlyTests(Conflict):
    def test_both_sides_are_kept_then_the_check_runs_then_the_push(self):
        order, real = [], goalconflict._run_check

        def check(argv, worktree):
            order.append(("check", argv, self.in_worktree(), len(self.pushes(self.calls))))
            return real(argv, worktree)
        with mock.patch.object(goalconflict, "_run_check", check):
            code, out, err = self.run_publish()
        self.assertEqual(code, 0, err)
        # the check saw both sides, and no push had run yet
        self.assertEqual(order, [("check", [sys.executable, "-B", "-m", "unittest", "tests.test_mine"], BOTH, 0)])
        self.assertEqual(self.mark.read_text(), "ran")
        merged = self.git(self.root, "rev-parse", REF)
        self.assertEqual(self.git(self.root, "rev-parse", f"{merged}^1", f"{merged}^2").split(), [self.tip, self.main])
        self.assertEqual(self.git(self.root, "show", f"{merged}:lines.txt") + "\n", BOTH)
        self.assertEqual(self.refs(), f"{REF} {merged}")
        self.assertEqual(len(self.pushes(self.calls)), 1)
        self.assertEqual(len(self.prs), 1)
        self.assertEqual(self.git(self.worktree, "status", "--porcelain", "--untracked-files=all"), "")
        self.assertEqual(self.entry_words(), ["merge tool starts", "merge tool ended", "conflict resolution starts",
                                              "conflict resolution ended", "push attempt starts", "push attempt ended"])
        self.assertEqual(self.entries()[3].checked, "Files resolved: 1. Check runs: 1. Merge commits: 1.")


class ChangedLineTests(Conflict):
    ours = "first, changed by the task\nfrom the task\nlast\n"
    theirs = "first, changed by main\nlast\n"

    def test_a_changed_line_is_not_resolved_and_publish_asks(self):
        self.assert_asks("conflict")
        self.assertFalse(self.mark.exists())


class ChangedOnOneSideTests(Conflict):
    theirs = "first\nfrom main\nlast, changed by main\n"

    def test_one_side_that_changes_a_line_is_enough_to_ask(self):
        self.assert_asks("conflict")


class DeletedLineTests(Conflict):
    base = "first\nold\nlast\n"
    ours = "first\nfrom the task\nlast\n"
    theirs = "first\nold\nfrom main\nlast\n"

    def test_a_deleted_line_is_not_resolved_and_publish_asks(self):
        self.assert_asks("conflict")
        self.assertFalse(self.mark.exists())


class DeletedFileTests(Conflict):
    theirs = None

    def test_a_file_deleted_on_main_is_not_resolved(self):
        self.assert_asks("conflict")


class FailingCheckTests(Conflict):
    test_text = MINE + "        self.fail('the check fails')\n"

    def test_no_push_when_the_check_fails_after_the_resolution(self):
        self.assert_asks("conflict_check")
        self.assertEqual(self.mark.read_text(), "ran")


class WritingCheckTests(Conflict):
    test_text = MINE + "        pathlib.Path('lines.txt').write_text(text + 'more\\n')\n"

    def test_no_push_when_the_check_changes_the_tree(self):
        code, _out, err = self.run_publish()
        self.assertEqual(code, 3, err)
        self.assertIn("(conflict_check)", err)
        self.assert_untouched()


class NoCheckTests(Conflict):
    checks = ("A test shows that both lines are kept",)

    def test_a_task_with_no_unittest_check_asks(self):
        self.assert_asks("conflict_no_check")


class ChangedPacketTests(Conflict):
    def test_a_packet_that_does_not_fit_its_hash_runs_nothing(self):
        t = gs.read_task(self.root, GOAL, TASK)
        gs.write_task(self.root, GOAL, TASK, dict(t, sha256="0" * 64))
        self.assert_asks("conflict_no_check")
        self.assertFalse(self.mark.exists())


class KillSwitchTests(Conflict):
    def test_no_push_when_the_switch_turns_on_while_the_conflict_is_resolved(self):
        real = goalconflict._resolve_files

        def resolve_then_stop(directory, unmerged):
            real(directory, unmerged)
            kill.turn_on(self.root, WHEN)
        with mock.patch.object(goalconflict, "_resolve_files", resolve_then_stop):
            code, _out, err = self.run_publish()
        self.assertEqual(code, 3, err)
        self.assertIn("(kill)", err)
        self.assertFalse(self.mark.exists())  # the check did not start
        self.assert_untouched()

    def test_no_push_when_the_switch_turns_on_while_the_check_runs(self):
        def check(argv, worktree):
            kill.turn_on(self.root, WHEN)
            return 0
        with mock.patch.object(goalconflict, "_run_check", check):
            code, _out, err = self.run_publish()
        self.assertEqual(code, 3, err)
        self.assertIn("(kill)", err)
        self.assert_untouched()


class OtherExitTests(Conflict):
    def test_an_exit_that_is_not_3_resolves_nothing(self):
        with mock.patch.object(goalpush, "_merge_tool", lambda w, e: 2):
            code, _out, err = self.run_publish()
        self.assertEqual(code, 2)
        self.assertIn("(merge_failed)", err)
        self.assert_untouched()


class PureTests(unittest.TestCase):
    def test_only_the_fixed_unittest_sentence_gives_an_argument_list(self):
        run = [sys.executable, "-B", "-m", "unittest"]
        self.assertEqual(goalconflict.check_argvs([CHECK, "python3 -B -m unittest tests.a tests.goal.b pass."]),
                         [run + ["tests.test_mine"], run + ["tests.a", "tests.goal.b"]])
        for text in ("python3 -m unittest passes", "python3 -m unittest discover passes",
                     "python3 -m unittest tests passes", "python3 -m unittest tests.a; rm -rf x passes",
                     "python3 -m unittest tests.a -k x passes", "rm -rf / passes",
                     "A test shows python3 -m unittest tests.a passes"):
            self.assertEqual(goalconflict.check_argvs([text]), [], text)

    def test_only_added_lines(self):
        self.assertTrue(goalconflict.only_adds([b"a\n", b"b\n"], [b"x\n", b"a\n", b"y\n", b"b\n"]))
        self.assertFalse(goalconflict.only_adds([b"a\n", b"b\n"], [b"b\n", b"a\n"]))
        self.assertFalse(goalconflict.only_adds([b"a\n", b"a\n"], [b"a\n"]))

    def test_a_conflict_with_base_lines_or_half_a_marker_is_not_kept(self):
        start, base, middle, end = (c * goalconflict.MARKER + b"\n" for c in (b"<", b"|", b"=", b">"))
        self.assertEqual(goalconflict.keep_both(b"a\n" + start + b"o\n" + base + middle + b"t\n" + end + b"z\n"),
                         b"a\no\nt\nz\n")
        self.assertIsNone(goalconflict.keep_both(start + b"o\n" + base + b"old\n" + middle + b"t\n" + end))
        self.assertIsNone(goalconflict.keep_both(start + b"o\n"))


if __name__ == "__main__":
    unittest.main()
