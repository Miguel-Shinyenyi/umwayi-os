"""Q-0415, Q-0437, Q-0438 (2026-12-14): `goal publish` runs the test files that the `quick` job of CI would run for
the branch, before the push, and sends a failure to the fix loop as a failed try.

Seen live on 2026-12-13: pull requests 399 and 402 were opened by umwayi and were red at once, on tests the quick job
named within two minutes (the order of `tools/ci_shards.json`, the docs test, the order of the goal commands). Each
then needed a person. A commit queue runs its fast checks before it takes an entry; this is that check.

The list comes from the repo's own `tools/ci_plan.py`, started in the task's worktree. The first class tests the list
alone, with the tool replaced. The others run a task through the real supervisor, as `tests/test_goalpublish_tests.py`
does, with the list replaced and real test files that run in the task's worktree. Nothing here uses the network."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import runsupport as rs
from tests.test_goalpublish_tests import FIRST, FIRST_ID, GOOD, ORIGIN_MAIN, SECOND, SECOND_ID, T1, TEST, Publish
from umwayi import goalfix as gf
from umwayi import goalgit as gg
from umwayi import goalpush
from umwayi import goalrun as gr
from umwayi import goalworktree

QUICK = "tests/goal/test_quickone.py"
QUICK_ID = "tests.goal.test_quickone"
QUICK_FAILS = "tests.goal.test_quickone.Quick.test_main_is_not_broken"
# fails once broken.txt of main is in the tree: a test of the repo that the task's change does not list
QUICK_TEST = """import os
import unittest


class Quick(unittest.TestCase):
    def test_main_is_not_broken(self):
        self.assertFalse(os.path.exists("broken.txt"))
"""


class QuickListTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-quick-test-")
        self.addCleanup(tmp.cleanup)
        self.tree = Path(tmp.name).resolve()
        self.calls = []
        self.answer, self.code = "quick_modules=\n", 0

        def tool(worktree, environ, out):
            self.calls.append((worktree, sorted(environ), out))
            if self.answer is not None:
                Path(out).write_text(self.answer, encoding="utf-8")
            return self.code

        patcher = mock.patch.object(goalpush, "_quick_tool", tool)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tool_files(self):
        for name in goalpush.QUICK_NEEDS:
            path = self.tree / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{}\n", encoding="utf-8")

    def test_file(self, *names):
        for name in names:
            path = self.tree / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")

    def quick(self):
        return goalpush.quick_modules(str(self.tree))

    def test_a_repo_without_the_tool_or_one_of_its_data_files_runs_nothing_and_starts_nothing(self):
        self.assertEqual((self.quick(), self.calls), ([], []))
        for missing in goalpush.QUICK_NEEDS:
            self.tool_files()
            (self.tree / missing).unlink()
            self.assertEqual((self.quick(), self.calls), ([], []), missing)

    def test_a_tool_file_that_is_a_link_or_a_folder_is_not_a_tool(self):
        self.tool_files()
        tool = self.tree / goalpush.QUICK_TOOL
        tool.unlink()
        tool.symlink_to(self.tree / "tools" / "ci_map.json")
        self.assertEqual((self.quick(), self.calls), ([], []))
        tool.unlink()
        tool.mkdir()
        self.assertEqual((self.quick(), self.calls), ([], []))

    def test_the_names_of_the_answer_come_back_in_order_each_once(self):
        self.tool_files()
        self.test_file("tests/test_b.py", "tests/goal/test_a.py")
        self.answer = "plan={}\nquick=true\nquick_modules=tests.test_b tests.goal.test_a tests.test_b\n"
        self.assertEqual(self.quick(), ["tests.test_b", "tests.goal.test_a"])
        self.assertEqual(len(self.calls), 1)

    def test_the_tool_runs_in_the_worktree_with_the_fixed_environment_and_writes_outside_it(self):
        self.tool_files()
        self.quick()
        worktree, names, out = self.calls[0]
        self.assertEqual(worktree, str(self.tree))
        self.assertEqual(names, sorted(goalpush._tool_environ()))
        self.assertFalse(os.path.realpath(out).startswith(str(self.tree) + os.sep))
        self.assertFalse(os.path.exists(os.path.dirname(out)), "the folder of the answer is removed")

    def test_a_name_that_is_no_test_file_of_the_worktree_is_left_out(self):
        self.tool_files()
        self.test_file("tests/test_here.py", "umwayi/cli.py", "tests/notatest.txt")
        self.answer = "quick_modules=tests.test_gone tests.test_here umwayi.cli os tests.notatest tests\n"
        self.assertEqual(self.quick(), ["tests.test_here"])

    def test_an_answer_that_is_not_the_line_is_nothing(self):
        self.tool_files()
        self.test_file("tests/test_here.py")
        for answer in ("", "quick=true\n", "quick_modules=tests.test_here; rm -rf /\n", "quick_modules=tests/test_here.py\n",
                       "quick_modules=tests.test_here  tests.test_here\n", " quick_modules=tests.test_here\n", None):
            self.answer = answer
            self.assertEqual(self.quick(), [], repr(answer))

    def test_a_tool_that_fails_or_does_not_end_is_nothing(self):
        self.tool_files()
        self.test_file("tests/test_here.py")
        self.answer = "quick_modules=tests.test_here\n"
        for code in (1, 2, 64, None):
            self.code = code
            self.assertEqual(self.quick(), [], code)
        self.code = 0
        self.assertEqual(self.quick(), ["tests.test_here"])

    def test_more_names_than_the_cap_is_nothing(self):
        self.tool_files()
        names = [f"tests/test_n{i}.py" for i in range(goalpush.QUICK_MAX + 1)]
        self.test_file(*names)
        modules = [n[:-3].replace("/", ".") for n in names]
        self.answer = "quick_modules=" + " ".join(modules[:-1]) + "\n"
        self.assertEqual(self.quick(), modules[:-1])
        self.answer = "quick_modules=" + " ".join(modules) + "\n"
        self.assertEqual(self.quick(), [])


class ToolTests(unittest.TestCase):
    def test_the_argument_list_is_fixed_and_names_origin_main(self):
        seen = []
        with mock.patch.object(gr, "_run_tool", lambda argv, worktree, environ: seen.append((list(argv), worktree)) or 0):
            self.assertEqual(goalpush._quick_tool("/w", {}, "/elsewhere/plan"), 0)
        argv, worktree = seen[0]
        self.assertEqual(argv[1:], ["-B", "-m", "tools.ci_plan", "--event", "pull_request", "--base", "origin/main",
                                    "--github-output", "/elsewhere/plan"])
        self.assertEqual(worktree, "/w")

    def test_the_real_tool_of_this_repo_writes_the_line_this_module_reads(self):
        from tools import ci_plan
        with tempfile.TemporaryDirectory() as folder:
            out = os.path.join(folder, "plan")
            with mock.patch("sys.stdout"), mock.patch("sys.stderr"):
                self.assertEqual(ci_plan.main(["--event", "push", "--github-output", out]), 0)
            lines = Path(out).read_text(encoding="utf-8").split("\n")
        found = [line for line in lines if line.startswith("quick_modules=")]
        self.assertEqual(len(found), 1)
        self.assertIsNotNone(goalpush._QUICK_LINE.fullmatch(found[0]), found[0])

    def test_this_repo_holds_the_tool_and_its_data_files(self):
        self.assertTrue(goalpush._has_quick_tool(str(Path(__file__).resolve().parents[1])))


class QuickPublish(Publish):
    """The repo holds a test file that the task does not list. `self.quick` is what the CI plan tool would name."""

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"UMWAYI_NEARBY_TESTS": "0"})  # G-0714a: this file pins the quick files at publish; the nearby run of the build would end the try first
        env.start()
        self.addCleanup(env.stop)
        path = self.root / QUICK
        path.parent.mkdir(parents=True, exist_ok=True)
        for folder in (self.root / "tests", path.parent):
            (folder / "__init__.py").touch()
        path.write_text(QUICK_TEST, encoding="utf-8")
        for name in goalpush.QUICK_NEEDS:  # the root holds the CI plan tool, so publish asks for the list
            (self.root / name).write_text("{}\n", encoding="utf-8")
        rs.git(self.root, "add", "tests", "tools")
        rs.git(self.root, "commit", "-q", "-m", "a test of the repo")
        self.quick = [QUICK_ID]
        self.asked = []

        def named(worktree):
            self.asked.append(worktree)
            return list(self.quick)

        patcher = mock.patch.object(goalpush, "quick_modules", named)
        patcher.start()
        self.addCleanup(patcher.stop)

    files = ("umwayi/piece1.py", FIRST, SECOND, "broken.txt")

    def reviewed_level(self, broken=False):
        """A task in review whose branch already holds all of origin/main: no merge is needed. `broken`: the task's
        own change breaks the test of the repo that it does not list."""
        goal = self.planned_goal()
        rs.git(self.root, "update-ref", ORIGIN_MAIN, "HEAD")
        written = {"umwayi/piece1.py": "x = 2\n", FIRST: TEST, SECOND: GOOD}
        if broken:
            written["broken.txt"] = "the task broke it\n"
        out = self.run_task(goal, T1, [{"steps": rs.builder_steps(files=written), "spend": 2},
                                       {"steps": rs.tester_steps(), "spend": 1}, {"steps": rs.check_steps(), "spend": 1}],
                            merge_main=self.MERGE_OK)  # Q-0542: the root's own tool would run; the double merges nothing
        self.assertEqual(out.state, "in review")
        self.order.clear()
        return goal


class AfterMergeTests(QuickPublish):
    def test_the_quick_files_run_after_the_listed_ones_and_before_the_push(self):
        goal = self.reviewed(broken=False)
        code, _out, err = self.publish(goal)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.order, ["merge", FIRST_ID, SECOND_ID, QUICK_ID, "push"])
        self.assertEqual(self.remote(), self.branch_tip(goal))
        self.assertEqual(self.state(goal, T1), "in review")

    def test_a_quick_file_the_packet_lists_too_runs_once(self):
        self.quick = [SECOND_ID, QUICK_ID, FIRST_ID]
        goal = self.reviewed(broken=False)
        code, _out, err = self.publish(goal)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.order, ["merge", FIRST_ID, SECOND_ID, QUICK_ID, "push"])

    def test_a_quick_file_that_fails_on_the_merged_tree_publishes_nothing_and_is_a_failed_fix_try(self):
        goal = self.reviewed(broken=True, written={"umwayi/piece1.py": "x = 2\n", FIRST: TEST, SECOND: GOOD})
        code, _out, err = self.publish(goal)
        self.assertEqual(code, 2, err)
        self.assertIn("(tests_failed)", err)
        self.assertEqual(self.order, ["merge", FIRST_ID, SECOND_ID, QUICK_ID])
        self.nothing_published()
        self.assertEqual(self.state(goal, T1), "failed")
        self.assertEqual(self.tries(goal), [(1, "failed")])
        self.assertEqual(gf.read_fix(self.root, goal, T1)["fix"]["names"], [QUICK_FAILS])

    def test_no_quick_file_is_as_before(self):
        self.quick = []
        goal = self.reviewed(broken=False)
        code, _out, err = self.publish(goal)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.order, ["merge", FIRST_ID, SECOND_ID, "push"])


class NoMergeNeededTests(QuickPublish):
    def test_a_branch_that_holds_main_runs_the_quick_files_alone_and_then_pushes(self):
        goal = self.reviewed_level()
        reviewed = self.branch_tip(goal)
        code, _out, err = self.publish(goal)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.order, [QUICK_ID, "push"])
        self.assertEqual((self.branch_tip(goal), self.remote()), (reviewed, reviewed))
        self.assertEqual(len(self.asked), 1)

    def test_a_quick_file_that_fails_there_publishes_nothing_and_is_a_failed_fix_try(self):
        goal = self.reviewed_level(broken=True)
        code, _out, err = self.publish(goal)
        self.assertEqual(code, 2, err)
        self.assertIn("(tests_failed)", err)
        self.assertEqual(self.order, [QUICK_ID])
        self.nothing_published()
        self.assertEqual(self.state(goal, T1), "failed")
        self.assertEqual(self.tries(goal), [(1, "failed")])
        self.assertEqual(gf.read_fix(self.root, goal, T1)["fix"]["names"], [QUICK_FAILS])

    def test_the_missing_worktree_is_made_again_for_the_quick_files(self):
        goal = self.reviewed_level()
        tree = self.tree_of(goal)
        self.assertFalse(os.path.lexists(tree), "this fixture removes the tree after the review")
        self.publish(goal)
        self.assertEqual(self.asked, [tree])

    def test_a_root_without_the_tool_asks_for_no_list_and_makes_no_worktree(self):
        goal = self.reviewed_level()
        (self.root / goalpush.QUICK_TOOL).unlink()
        code, _out, err = self.publish(goal)
        self.assertEqual(code, 0, err)
        self.assertEqual((self.order, self.asked, os.path.lexists(self.tree_of(goal))), (["push"], [], False))

    def test_no_quick_file_there_starts_no_test_and_pushes(self):
        self.quick = []
        goal = self.reviewed_level()
        code, _out, err = self.publish(goal)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.order, ["push"])

    def test_a_worktree_that_is_not_clean_runs_nothing_and_the_push_goes_on_as_before(self):
        goal = self.reviewed_level()
        self.assertIsNone(goalworktree.ensure(self.root, goal, T1))
        (Path(self.tree_of(goal)) / "left.txt").write_text("not committed\n", encoding="utf-8")
        code, _out, err = self.publish(goal)
        self.assertEqual(code, 0, err)
        self.assertEqual((self.order, self.asked), (["push"], []))

    def tree_of(self, goal):
        return gg.worktree_path(gg.real_root(self.root), goal, T1)


if __name__ == "__main__":
    unittest.main()
