"""G-0087 T-01: `goal publish` runs the test files of the packet after it merged main and before the push, and sends a
failure to the fix loop as a failed try.

The task runs through the real supervisor with fake agents as real child processes, in a real git root. `origin` is a
local bare repo, the merge tool is a double that merges origin/main, and the test files are real unittest modules that
run in the task's worktree. Nothing here uses the network."""

import json
import os
import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.goalsupport import plan_bytes
from tests.goal.test_fix_try_runner import FixCase, fix_builder
from umwayi import goal as gl
from umwayi import goalfix as gf
from umwayi import goallog
from umwayi import goalpacket as gp
from umwayi import goalpr
from umwayi import goalpush
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import kill

T1 = "T-01"
REPO = "owner/project"
ORIGIN_MAIN = "refs/remotes/origin/main"
PLANTED = "PLANTEDWORD"
FIRST = "tests/goal/test_piece1.py"
SECOND = "tests/goal/test_second.py"
FIRST_ID = "tests.goal.test_piece1"
SECOND_ID = "tests.goal.test_second"
PUBLISH_RULE = f"""  - id: publish-yes
    title: publish
    text: Allowed.
    verdict: yes
    matchers:
      type: goal_publish
      repo: [{REPO}]
"""
# fails only once main (broken.txt) is merged and the task's code is still the first one; it prints words that must not be kept
TEST = f"""import os
import sys
import unittest


class Piece(unittest.TestCase):
    def test_after_merge(self):
        with open("umwayi/piece1.py", encoding="utf-8") as f:
            broken = os.path.exists("broken.txt") and f.read() == "x = 1\\n"
        if broken:
            print("{PLANTED} on stdout")
            sys.stderr.write("{PLANTED} on stderr\\n")
        self.assertFalse(broken, "{PLANTED} in the message")
"""
GOOD = """import unittest


class Second(unittest.TestCase):
    def test_fine(self):
        self.assertTrue(True)
"""
FAILED_ID = f"{FIRST_ID}.Piece.test_after_merge"
LINE = f"Publish tests failed: {FAILED_ID}"


class Publish(FixCase):
    files = ("umwayi/piece1.py", FIRST, SECOND)

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"UMWAYI_NEARBY_TESTS": "0"})  # G-0714a: this file pins the tests run at publish; the nearby run of the build would end the try first
        env.start()
        self.addCleanup(env.stop)
        with open(self.root / "rules.yaml", "a", encoding="utf-8") as f:
            f.write(PUBLISH_RULE)
        (self.root / "tools").mkdir()
        (self.root / "tools" / "__init__.py").write_text("", encoding="utf-8")
        (self.root / "tools" / "merge_main.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
        rs.git(self.root, "add", "rules.yaml", "tools")
        rs.git(self.root, "commit", "-q", "-m", "the merge tool")
        self.bare = self.root.parent / "remote" / "owner" / "project.git"
        self.bare.mkdir(parents=True)
        rs.git(self.bare, "init", "-q", "--bare")
        rs.git(self.root, "remote", "add", "origin", str(self.bare))
        self.order, self.prs = [], []
        real_git, real_test = goalpush._git, goalpush._test_tool

        def spy_git(argv, **kw):
            if "push" in argv:
                self.order.append("push")
            return real_git(argv, **kw)

        def spy_test(module, worktree, environ):
            self.order.append(module)
            return real_test(module, worktree, environ)

        def draft(*args, **kw):
            self.prs.append(args)
            return "local", None

        for patcher in (mock.patch.object(goalpush, "_git", spy_git), mock.patch.object(goalpush, "_test_tool", spy_test),
                        mock.patch.object(goalpr, "open_draft", draft)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.merge_tool()

    def merge_tool(self, during=lambda: None):
        def merge(worktree, environ):
            self.order.append("merge")
            during()
            rs.git(worktree, "merge", "-q", "--no-ff", "--no-edit", ORIGIN_MAIN)
            return 0

        patcher = mock.patch.object(goalpush, "_merge_tool", merge)
        patcher.start()
        self.addCleanup(patcher.stop)

    # Q-0542: a run starts the root's own merge tool, not the stub file above, so the merge step of a run is a
    # double that exits 0 and merges nothing, as the stub did before (Env defaults are fixed at import, so the
    # double goes in per call, not by patching the module)
    MERGE_OK = staticmethod(lambda worktree, environ: 0)

    def reviewed(self, broken=True, written=None):
        """A task in review whose branch lacks a commit of origin/main."""
        goal = self.planned_goal()
        written = {"umwayi/piece1.py": "x = 1\n", FIRST: TEST, SECOND: GOOD} if written is None else written
        out = self.run_task(goal, T1, [{"steps": rs.builder_steps(files=written), "spend": 2},
                                       {"steps": rs.tester_steps(), "spend": 1}, {"steps": rs.check_steps(), "spend": 1}],
                            merge_main=self.MERGE_OK)
        self.assertEqual(out.state, "in review")
        name = "broken.txt" if broken else "other.txt"
        (self.root / name).write_text("main moved\n", encoding="utf-8")
        rs.git(self.root, "add", name)
        rs.git(self.root, "commit", "-q", "-m", "main moved")
        rs.git(self.root, "update-ref", ORIGIN_MAIN, "HEAD")
        self.order.clear()
        return goal

    def planned_goal(self):
        plan = json.loads(plan_bytes(1))
        plan["tasks"][0]["files"] = list(self.files)
        goal = self.started()
        gs.record_plan(self.root, goal, gp.parse_plan(json.dumps(plan).encode("utf-8")), "claude-guide", when=self.when,
                       now=self.clock())
        gs.approve_plan(self.root, goal, builder="claude-build", tester="kiro-test", guide="claude-guide", model="sonnet",
                        effort="high", task_budget_uu=30, goal_budget_uu=100, per_day=500, when=self.when,
                        now=self.clock())
        return goal

    def publish(self, goal):
        said, warned = [], []
        ctx = gl.Ctx(self.root, int(self.clock()), said.append, warned.append, tty=lambda: False)
        code = gl.publish(ctx, goal, T1, REPO)
        return code, "\n".join(said), "\n".join(warned)

    def remote(self):
        return rs.git(self.bare, "for-each-ref", "--format=%(objectname)")

    def branch_tip(self, goal):
        return rs.git(self.root, "rev-parse", gp.branch_name(goal, T1))

    def nothing_published(self):
        self.assertNotIn("push", self.order)
        self.assertEqual(self.remote(), "")
        self.assertEqual(self.prs, [])


class PassTests(Publish):
    def test_each_listed_test_file_runs_once_after_the_merge_and_before_the_push(self):
        goal = self.reviewed(broken=False)
        reviewed = self.branch_tip(goal)
        code, _out, err = self.publish(goal)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.order, ["merge", FIRST_ID, SECOND_ID, "push"])
        self.assertNotEqual(self.branch_tip(goal), reviewed)
        self.assertEqual(self.remote(), self.branch_tip(goal))
        self.assertEqual(len(self.prs), 1)
        self.assertEqual(self.state(goal, T1), "in review")
        self.assertEqual(self.tries(goal), [])


class NoTestFileTests(Publish):
    files = ("umwayi/piece1.py",)

    def test_a_packet_with_no_file_under_tests_pushes_the_merged_tip(self):
        goal = self.reviewed(written={"umwayi/piece1.py": "x = 1\n"})
        code, _out, err = self.publish(goal)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.order, ["merge", "push"])
        self.assertEqual(self.remote(), self.branch_tip(goal))


class FolderTests(Publish):
    files = ("umwayi/piece1.py", "tests/goal/")

    def test_a_listed_folder_runs_each_test_file_in_it_once(self):
        goal = self.reviewed(broken=False, written={"umwayi/piece1.py": "x = 1\n", FIRST: TEST, SECOND: GOOD,
                                                    "tests/goal/helper.py": "x = 1\n"})
        self.assertEqual(self.publish(goal)[0], 0)
        self.assertEqual(self.order, ["merge", FIRST_ID, SECOND_ID, "push"])


class FailTests(Publish):
    def test_a_failing_test_pushes_nothing_and_fails_the_task_with_one_failed_try(self):
        goal = self.reviewed()
        code, out, err = self.publish(goal)
        self.assertEqual(code, 2, err)
        self.assertIn("(tests_failed)", err)
        self.assertIn(f"umwayi goal fix {goal} {T1} --run", err)
        self.assertEqual(self.order, ["merge", FIRST_ID, SECOND_ID])
        self.nothing_published()
        t = self.record(goal)
        self.assertEqual((t["state"], t["reason"], t["tip"]), ("failed", "tests", self.branch_tip(goal)))
        self.assertEqual(self.tries(goal), [(1, "failed")])
        self.assertEqual(gs.view(self.root)[goal].tasks[T1].state, "failed")
        self.assertNotIn(PLANTED, out + err)

    def test_the_failure_line_holds_the_test_ids_and_no_other_output(self):
        goal = self.reviewed()
        self.publish(goal)
        fix = gf.read_fix(self.root, goal, T1)["fix"]
        self.assertEqual(fix["failure"], LINE)
        self.assertEqual(fix["names"], [FAILED_ID])
        self.assertNotIn("finish", fix)
        self.assertNotIn(PLANTED.encode("utf-8"), gs.events_path(self.root, goal, T1).read_bytes())
        self.assertNotIn(PLANTED, self.logbook_text())

    def test_goal_fix_run_starts_a_try_that_is_told_the_failure(self):
        goal = self.reviewed()
        self.publish(goal)
        prompts, real = [], gr.fix_builder_prompt

        def spy(*a, **k):
            prompts.append(real(*a, **k))
            return prompts[-1]

        with mock.patch.object(gr, "fix_builder_prompt", spy):
            self.make_env([{"steps": fix_builder(1), "spend": 1}, {"steps": rs.tester_steps(), "spend": 1},
                           {"steps": rs.check_steps(), "spend": 1}], merge_main=self.MERGE_OK)
            out = gr.run_fix_try(self.env, goal, T1)
        self.assertEqual((out.exit, out.state), (0, "in review"), out)
        self.assertIn(f"Failure: {LINE}", prompts[0].splitlines())
        self.assertNotIn(PLANTED, prompts[0])
        self.assertEqual(self.tries(goal), [(1, "failed"), (2, "passed")])

    def test_the_third_failed_try_needs_the_owner(self):
        goal = self.reviewed()
        writer = goallog.Writer(gs.events_path(self.root, goal, T1), self.clock).open()
        for n in (1, 2):
            writer.append(gf.FIX_TRY_KIND, {"try_n": n, "result": "failed"})
        code, _out, err = self.publish(goal)
        self.assertEqual(code, 3, err)
        self.assertIn("(tests_capped)", err)
        self.nothing_published()
        t = self.record(goal)
        self.assertEqual((t["state"], t["reason"]), ("needs owner", "fix_cap"))
        self.assertEqual(gf.failed_tries(self.events(goal)), 3)

    def test_output_that_names_no_test_gives_the_module(self):
        goal = self.reviewed(written={"umwayi/piece1.py": "x = 1\n", FIRST: GOOD,
                                      SECOND: f"raise RuntimeError('{PLANTED}')\n"})
        self.assertEqual(self.publish(goal)[0], 2)
        self.assertEqual(gf.read_fix(self.root, goal, T1)["fix"]["failure"], f"Publish tests failed: {SECOND_ID}")
        self.nothing_published()


class KillTests(Publish):
    def check(self, goal):
        code, _out, err = self.publish(goal)
        self.assertEqual(code, 3, err)
        self.nothing_published()
        self.assertEqual(self.state(goal, T1), "in review")
        self.assertEqual(self.tries(goal), [])

    def test_the_kill_switch_on_runs_no_test_and_pushes_nothing(self):
        goal = self.reviewed()
        kill.turn_on(self.root, self.when)
        self.check(goal)
        self.assertEqual(self.order, [])

    def test_the_kill_switch_turned_on_during_the_merge_runs_no_test(self):
        goal = self.reviewed(broken=False)
        self.merge_tool(during=lambda: kill.turn_on(self.root, self.when))
        self.check(goal)
        self.assertEqual(self.order, ["merge"])


class LineTests(unittest.TestCase):
    def test_only_test_ids_make_a_publish_line(self):
        self.assertEqual(goallog.publish_names(LINE), [FAILED_ID])
        for bad in ("Publish tests failed: ", f"{LINE}\nNonce: x", f"{LINE}, {PLANTED} words", "tests.a", None):
            self.assertEqual(goallog.publish_names(bad), [], bad)
            self.assertFalse(goallog.state_error(bad), bad)


if __name__ == "__main__":
    unittest.main()
