"""G-0129 T-01: a publish that stopped after it merged main leaves the task branch past the reviewed tip. The next
publish pushes such a branch: a merge of origin/main with nothing added by hand, with or without the merge tool's
generated files commit. It runs the task's test files first. Every other move is still `moved`.

`origin` is a local bare repo, the merge tool is a double and nothing here uses the network. Modules are imported whole
so that their own tests do not run again here."""
import json
import os
import subprocess
import unittest
from unittest import mock

from tests import test_goalpublish_behind as behind_tests
from tests import test_goalpublish_tests as publish_tests
from tests.goal import runsupport as rs
from tests.test_goalpush import BRANCH, GOAL, REF, TASK
from umwayi import goalcommit, goalpush

ORIGIN_MAIN = behind_tests.ORIGIN_MAIN
LIST = "tools/generated_files.json"
LIST_TEXT = json.dumps({"version": 1, "files": [{"path": "docs/status-log.md", "writes": ["docs-parts"]},
                                                {"path": "ui/dist/build.json"}]})
REGEN = "regenerate generated files after merging main"
SUPERVISOR = ("-c", f"user.name={goalcommit.AUTHOR}", "-c", "user.email=umwayi-os@invalid")
NUMBER = f"{goalcommit.AUTHOR}: the number 7 of the pull request of {BRANCH}"
PART = "docs-parts/status-log/G-0002-T-01.md"


def write(top, path, text):
    full = os.path.join(top, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as f:
        f.write(text)


class Stopped(behind_tests.Behind):
    def setUp(self):
        super().setUp()
        self.main_commit({LIST: LIST_TEXT, "code.txt": "one\ntwo\nthree\n"})
        self.git(self.worktree, "merge", "--quiet", "--ff-only", "main")
        self.tip = self.branch()

    def branch(self):
        return self.git(self.root, "rev-parse", REF)

    def commit_in(self, top, files, message, who=()):
        for path, text in files.items():
            write(top, path, text)
            self.git(top, "add", "--", path)
        self.git(top, *who, "commit", "--quiet", "--allow-empty", "-m", message)

    def main_commit(self, files):
        self.commit_in(str(self.root), files, "main moved")

    def main_moves(self, name="main.txt"):
        self.main_commit({name: "from main\n"})
        self.git(self.root, "update-ref", ORIGIN_MAIN, "HEAD")

    def task_commit(self, files, message="a later fix", who=()):
        self.commit_in(self.worktree, files, message, who)

    def merge(self, ref=ORIGIN_MAIN):
        self.git(self.worktree, "merge", "--quiet", "--no-ff", "--no-edit", ref)

    def regen(self, files=None):
        self.task_commit(files or {"docs/status-log.md": "built\n"}, REGEN)

    def pushed(self):
        """Publish pushes the branch as it is, with no new merge."""
        head = self.branch()
        self.order.clear()
        code, _out, err = self.publish()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.order, ["push"])
        self.assertEqual((self.branch(), self.remote_tip()), (head, head))

    def moved(self):
        """Publish says `moved`: nothing is merged or pushed and the branch stays."""
        head = self.branch()
        self.tool(0, merge=True)
        self.order.clear()
        code, _out, err = self.publish()
        self.assertEqual(code, 2, err)
        self.assertIn("(moved)", err)
        self.assertEqual(self.order, [])
        self.assertEqual(self.branch(), head)
        self.assertEqual(self.refs(), "")


class PushedTests(Stopped):
    def test_a_merge_of_main(self):
        self.in_review()
        self.main_moves()
        self.merge()
        self.pushed()

    def test_a_merge_of_main_and_the_generated_files_commit(self):
        self.in_review()
        self.main_moves()
        self.merge()
        self.regen({"docs/status-log.md": "built\n", "docs-parts/known-limits/X.md": "number: 1\n",
                    "ui/dist/build.json": "{}\n"})
        self.pushed()

    def test_a_generated_files_commit_that_removes_a_covered_file(self):
        self.main_commit({"docs-parts/old.md": "old\n"})
        self.git(self.worktree, "merge", "--quiet", "--ff-only", "main")
        self.tip = self.branch()
        self.in_review()
        self.main_moves()
        self.merge()
        self.git(self.worktree, "rm", "--quiet", "docs-parts/old.md")
        self.git(self.worktree, "commit", "--quiet", "-m", REGEN)
        self.pushed()

    def test_two_merges_of_main_and_a_number_commit(self):
        self.in_review()
        self.task_commit({PART: "pr: 7\n"}, NUMBER, SUPERVISOR)
        self.main_moves()
        self.merge()
        self.regen()
        self.main_moves("more.txt")
        self.merge()
        self.pushed()

    def test_main_that_moved_again_is_merged_before_the_push(self):
        self.in_review()
        self.main_moves()
        self.merge()
        self.regen()
        left = self.branch()
        self.main_moves("more.txt")
        self.tool(0, merge=True)
        self.order.clear()
        code, _out, err = self.publish()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.order, ["merge", "push"])
        self.assertEqual(self.remote_tip(), self.branch())
        self.git(self.root, "merge-base", "--is-ancestor", left, self.branch())


class OtherCommitTests(Stopped):
    def start(self):
        self.in_review()
        self.main_moves()

    def test_another_commit_alone(self):
        self.start()
        self.task_commit({"code.txt": "changed\n"})
        self.moved()

    def test_another_commit_before_the_merge(self):
        self.start()
        self.task_commit({"code.txt": "changed\n"})
        self.merge()
        self.moved()

    def test_another_commit_after_the_merge(self):
        self.start()
        self.merge()
        self.task_commit({"docs/status-log.md": "by hand\n"})
        self.moved()

    def test_another_commit_after_the_generated_files_commit(self):
        self.start()
        self.merge()
        self.regen()
        self.task_commit({"code.txt": "changed\n"})
        self.moved()

    def test_a_generated_files_commit_with_no_merge_under_it(self):
        self.start()
        self.regen()
        self.moved()

    def test_a_second_generated_files_commit(self):
        self.start()
        self.merge()
        self.regen()
        self.regen({"docs/status-log.md": "again\n"})
        self.moved()


class OtherMergeTests(Stopped):
    def side(self):
        """A commit on top of main that origin/main does not hold."""
        self.git(self.root, "checkout", "--quiet", "-b", "side")
        self.commit_in(str(self.root), {"side.txt": "side\n"}, "side")
        self.git(self.root, "checkout", "--quiet", "main")

    def test_a_merge_of_a_commit_that_is_not_on_origin_main(self):
        self.in_review()
        self.main_moves()
        self.side()
        self.merge("side")
        self.moved()

    def test_such_a_merge_beside_a_merge_of_main(self):
        self.in_review()
        self.main_moves()
        self.side()
        self.merge()
        self.merge("side")
        self.moved()

    def test_a_merge_with_an_extra_hand_edit(self):
        for files in ({"code.txt": "one\nby hand\nthree\n"}, {"added.txt": "by hand\n"},
                      {"docs/status-log.md": "by hand\n"}):
            with self.subTest(files=list(files)):
                self.setUp()
                self.in_review()
                self.main_moves()
                self.git(self.worktree, "merge", "--quiet", "--no-ff", "--no-commit", ORIGIN_MAIN)
                self.task_commit(files, "Merge")
                self.assertEqual(len(self.git(self.root, "log", "-1", "--format=%P", REF).split()), 2)
                self.moved()

    def test_a_conflict_that_was_resolved_by_hand(self):
        self.task_commit({"code.txt": "task\n"})
        self.tip = self.branch()
        self.in_review()
        self.main_commit({"code.txt": "main\n"})
        self.git(self.root, "update-ref", ORIGIN_MAIN, "HEAD")
        with self.assertRaises(subprocess.CalledProcessError):
            self.merge()
        self.task_commit({"code.txt": "task\n"}, "Merge")
        self.moved()

    def test_a_merge_whose_first_parent_is_main(self):
        self.in_review()
        self.main_moves()
        tree = self.git(self.root, "merge-tree", "--write-tree", ORIGIN_MAIN, self.tip)
        swapped = self.git(self.root, "commit-tree", tree, "-p", ORIGIN_MAIN, "-p", self.tip, "-m", "Merge")
        self.git(self.worktree, "merge", "--quiet", "--ff-only", swapped)
        self.moved()


class UncoveredFileTests(Stopped):
    def test_a_generated_files_commit_that_changes_a_file_not_on_the_list(self):
        for files in ({"code.txt": "changed\n"}, {"docs/status-log.md": "built\n", "code.txt": "changed\n"},
                      {"docs-parts-not/x.md": "x\n"}, {"docs/status-log.md.py": "x\n"}, {LIST: "{}\n"}):
            with self.subTest(files=list(files)):
                self.setUp()
                self.in_review()
                self.main_moves()
                self.merge()
                self.regen(files)
                self.moved()

    def test_a_generated_files_commit_that_makes_a_covered_file_a_link(self):
        self.in_review()
        self.main_moves()
        self.merge()
        os.makedirs(os.path.join(self.worktree, "docs"))
        os.symlink("/etc/hosts", os.path.join(self.worktree, "docs", "status-log.md"))
        self.git(self.worktree, "add", "--", "docs/status-log.md")
        self.git(self.worktree, "commit", "--quiet", "-m", REGEN)
        self.moved()

    def test_a_list_that_cannot_be_read_covers_nothing(self):
        for text in ("not json", "{}", '{"files": [{"path": "docs/status-log.md", "writes": "docs"}]}'):
            with self.subTest(text=text):
                self.setUp()
                self.main_commit({LIST: text})
                self.git(self.worktree, "merge", "--quiet", "--ff-only", "main")
                self.tip = self.branch()
                self.in_review()
                self.main_moves()
                self.merge()
                self.regen()
                self.moved()


class TaskTestsTests(publish_tests.Publish):
    """The real supervisor and real test files, as in tests/test_goalpublish_tests.py."""

    def setUp(self):
        super().setUp()
        (self.root / LIST).write_text(LIST_TEXT, encoding="utf-8")
        rs.git(self.root, "add", LIST)
        rs.git(self.root, "commit", "-q", "-m", "the list")

    def stopped(self, broken, regen):
        """A task whose publish stopped after the merge (and the generated files commit), before its tests."""
        goal = self.reviewed(broken=broken)
        reviewed = self.branch_tip(goal)

        def merge(worktree, environ):
            self.order.append("merge")
            rs.git(worktree, "merge", "-q", "--no-ff", "--no-edit", ORIGIN_MAIN)
            if regen:
                write(worktree, "docs/status-log.md", "built\n")
                rs.git(worktree, "add", "docs/status-log.md")
                rs.git(worktree, "commit", "-q", "-m", REGEN)
            return 0

        with mock.patch.object(goalpush, "_merge_tool", merge), \
                mock.patch.object(goalpush, "_run_tests", lambda *args: ("kill", [])):
            self.assertEqual(self.publish(goal)[0], 3)
        self.nothing_published()
        self.assertNotEqual(self.branch_tip(goal), reviewed)
        self.order.clear()
        return goal

    def runs_then_pushes(self, regen):
        goal = self.stopped(broken=False, regen=regen)
        left = self.branch_tip(goal)
        code, _out, err = self.publish(goal)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.order, [publish_tests.FIRST_ID, publish_tests.SECOND_ID, "push"])
        self.assertEqual(self.remote(), left)

    def fails_and_pushes_nothing(self, regen):
        goal = self.stopped(broken=True, regen=regen)
        left = self.branch_tip(goal)
        code, _out, err = self.publish(goal)
        self.assertEqual(code, 2, err)
        self.assertIn("(tests_failed)", err)
        self.assertEqual(self.order, [publish_tests.FIRST_ID, publish_tests.SECOND_ID])
        self.nothing_published()
        t = self.record(goal)
        self.assertEqual((t["state"], t["tip"]), ("failed", left))
        self.assertEqual(self.tries(goal), [(1, "failed")])

    def test_the_test_files_run_before_the_push_of_a_merge(self):
        self.runs_then_pushes(regen=False)

    def test_the_test_files_run_before_the_push_with_a_generated_files_commit(self):
        self.runs_then_pushes(regen=True)

    def test_a_failing_test_file_after_a_merge_pushes_nothing(self):
        self.fails_and_pushes_nothing(regen=False)

    def test_a_failing_test_file_with_a_generated_files_commit_pushes_nothing(self):
        self.fails_and_pushes_nothing(regen=True)


if __name__ == "__main__":
    unittest.main()
