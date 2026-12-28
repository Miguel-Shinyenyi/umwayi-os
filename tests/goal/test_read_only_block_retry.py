"""G-M0196: a first build that a No rule refused a read-only shell call (action type tool_bash or tool_shell, not a chain
rule) is not parked as needs owner (ask). The task gets one fix try whose packet holds the allowed form that names the Read
and Grep tools; a second refusal of the same call parks the task as needs owner (ask) and no third try starts; a task whose
files all exist and whose checks pass is closed as already_done instead of retried.

The fake builder asks the real Kiro hook (adapters/kiro/hook.py), which asks the real `umwayi check` in the root, as in
tests/goal/test_blocked.py. The blocked call is a `Bash` tool call, so its fixed words are action type tool_bash with the
command word of the call.
"""

import json
import os
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import goal as gl
from umwayi import goalfix as gf
from umwayi import goallog
from umwayi import goalloop
from umwayi import goalpacket as gp
from umwayi import goalrun as gr
from umwayi import goalstate as gs

T1 = "T-01"
BASH_LS = {"tool_name": "Bash", "tool_input": {"command": "ls"}}
BASH_PWD = {"tool_name": "Bash", "tool_input": {"command": "pwd"}}
RULES = rs.RULES + """  - id: kiro-no-read-shell
    title: Read-only shell calls are refused
    text: Use the Read and Grep tools instead.
    verdict: no
    matchers:
      platform: kiro
      type: tool_bash
"""
BLOCK_LS = {"rule": "kiro-no-read-shell", "answer": "No", "type": "tool_bash", "command": "ls"}
BLOCK_PWD = {"rule": "kiro-no-read-shell", "answer": "No", "type": "tool_bash", "command": "pwd"}


class ReadOnlyBlockWordsTests(unittest.TestCase):
    def test_read_only_block_is_a_no_shell_block_of_a_non_chain_rule(self):
        self.assertTrue(gf.read_only_block(BLOCK_LS))
        self.assertTrue(gf.read_only_block({"rule": "r", "answer": "No", "type": "tool_shell"}))
        for bad in ({"rule": "r", "answer": "Ask me first", "type": "tool_bash"},
                    {"rule": "r", "answer": "No", "type": "tool_execute_bash"},
                    {"rule": "r", "answer": "No", "type": "tool_delete_file"},
                    {"rule": "oc-build-no-chain", "answer": "No", "type": "tool_bash", "command": "git"},
                    None, "x"):
            with self.subTest(bad=bad):
                self.assertFalse(gf.read_only_block(bad))

    def test_the_allowed_form_names_the_read_and_grep_tools(self):
        self.assertEqual(gf.block_form(BLOCK_LS), gf.READ_ONLY_FORM)
        self.assertIn("Read tool", gf.READ_ONLY_FORM)
        self.assertIn("Grep tool", gf.READ_ONLY_FORM)

    def test_read_only_repeated_reads_the_recorded_blocks(self):
        free = {"kind": goallog.BLOCK_FREE_KIND, "data": {"try_n": 1, "blocked": dict(BLOCK_LS)}}
        tried = {"kind": gf.FIX_TRY_KIND, "data": {"try_n": 1, "result": "failed", "cause": "tool_blocked_by_rule",
                                                 "blocked": dict(BLOCK_LS)}}
        self.assertTrue(gf.read_only_repeated([free], BLOCK_LS))
        self.assertTrue(gf.read_only_repeated([tried], BLOCK_LS))
        self.assertFalse(gf.read_only_repeated([free], BLOCK_PWD))
        self.assertFalse(gf.read_only_repeated([], BLOCK_LS))
        self.assertFalse(gf.read_only_repeated([{"kind": "state", "data": {}}], BLOCK_LS))


def no_claim(case):
    """The driver sets UMWAYI_CLAIM=1 in its own environment; these tests run their own fake world, with no remote."""
    patcher = mock.patch.dict(os.environ)
    patcher.start()
    case.addCleanup(patcher.stop)
    os.environ.pop("UMWAYI_CLAIM", None)
    os.environ.pop("UMWAYI_QUEUE_SIDE", None)


class ReadOnlyRetryTests(rs.RunCase):
    def setUp(self):
        super().setUp()
        no_claim(self)
        (self.root / "rules.yaml").write_text(RULES, encoding="utf-8")

    def ctx(self):
        return gl.Ctx(self.root, int(self.clock()), self.out.append, self.out.append, tty=lambda: False,
                      gate=lambda root, name, workdir=None: None, env_kw={})

    def blocked_build(self, hook=BASH_LS):
        goal = self.approved(1)
        out = self.run_task(goal, T1, [{"steps": [{"hook": hook, "exit_if_blocked": 2}], "spend": 2}])
        return goal, out

    def fix(self, goal, scripts):
        self.make_env(scripts)
        return gr.run_fix_try(self.env, goal, T1)

    def events(self, goal):
        return goallog.read(gs.events_path(self.root, goal, T1).read_bytes())[0]

    def tries(self, goal):
        return [(e["data"]["try_n"], e["data"]["result"]) for e in self.events(goal) if e["kind"] == gf.FIX_TRY_KIND]

    def record(self, goal):
        return gs.read_task(self.root, goal, T1)

    def test_a_read_only_block_ends_failed_for_one_fix_try_not_needs_owner(self):
        goal, out = self.blocked_build()
        self.assertEqual((out.exit, out.state, out.reason, out.word), (2, "failed", "builder", "tool_blocked_by_rule"))
        self.assertEqual((self.record(goal)["state"], self.record(goal)["reason"]), ("failed", "builder"))
        free = [e for e in self.events(goal) if e["kind"] == goallog.BLOCK_FREE_KIND]
        self.assertEqual(len(free), 1)
        self.assertEqual(free[0]["data"]["blocked"], BLOCK_LS)
        lines = gf.free_block_lines(self.events(goal))
        self.assertTrue(any(gf.READ_ONLY_FORM in line for line in lines), lines)
        self.assertEqual(self.tries(goal), [])

    def test_the_fix_try_packet_holds_the_allowed_form_and_the_task_reaches_review(self):
        goal, _out = self.blocked_build()
        prompt = self.root.parent / "fix-prompt.txt"
        steps = [{"prompt_to": str(prompt)}] + rs.builder_steps(goal, T1)
        out = self.fix(goal, [{"steps": steps, "spend": 1}, {"steps": rs.tester_steps(), "spend": 1},
                              {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual((out.exit, out.state), (0, "in review"), out)
        text = prompt.read_text(encoding="utf-8")
        self.assertIn(gf.READ_ONLY_FORM, text)
        self.assertIn("Read tool", text)
        self.assertIn("Grep tool", text)
        self.assertEqual(self.tries(goal), [(1, "passed")])

    def test_a_second_refusal_of_the_same_call_parks_needs_owner_and_starts_no_third_try(self):
        goal, _out = self.blocked_build()
        out = self.fix(goal, [{"steps": [{"hook": BASH_LS, "exit_if_blocked": 2}], "spend": 1}])
        self.assertEqual((out.exit, out.state, out.reason, out.word), (3, "needs owner", "ask", "tool_blocked_by_rule"))
        self.assertEqual((self.record(goal)["state"], self.record(goal)["reason"]), ("needs owner", "ask"))
        self.assertEqual(self.tries(goal), [(1, "failed")])
        last = [e for e in self.events(goal) if e["kind"] == gf.FIX_TRY_KIND][-1]
        self.assertEqual(last["data"]["cause"], "tool_blocked_by_rule")
        self.assertEqual(last["data"]["blocked"], BLOCK_LS)
        self.assertEqual(self.record(goal)[gs.BLOCKED_KEY], BLOCK_LS)
        again = self.fix(goal, [{"steps": rs.builder_steps(goal, T1), "spend": 1}])
        self.assertEqual(again.exit, 2)
        self.assertEqual(self.children.started(), 0, "a task that needs the owner starts no third try")
        self.assertEqual(self.tries(goal), [(1, "failed")])

    def test_a_second_refusal_of_a_different_call_is_counted_and_the_task_stays_failed(self):
        goal, _out = self.blocked_build()
        out = self.fix(goal, [{"steps": [{"hook": BASH_PWD, "exit_if_blocked": 2}], "spend": 1}])
        self.assertEqual((out.exit, out.state, out.reason, out.word), (2, "failed", "builder", "tool_blocked_by_rule"))
        self.assertEqual((self.record(goal)["state"], self.record(goal)["reason"]), ("failed", "builder"))
        self.assertEqual(self.tries(goal), [(1, "failed")])

    def test_a_task_whose_files_exist_and_whose_checks_pass_is_closed_not_retried(self):
        (self.root / "tests").mkdir(exist_ok=True)
        (self.root / "tests" / "test_piece1.py").write_text(
            "import unittest\n\n\nclass Piece1Test(unittest.TestCase):\n    def test_piece1(self):\n        self.assertEqual(1 + 1, 2)\n",
            encoding="utf-8")
        (self.root / "umwayi" / "piece1.py").write_text("x = 1\n", encoding="utf-8")
        rs.git(self.root, "add", "tests/test_piece1.py", "umwayi/piece1.py")
        rs.git(self.root, "commit", "-q", "-m", "the files of the task are already there")
        plan = {"tasks": [{"goal": "Do the numbered piece of work number 1 now.", "context": ["umwayi/notes.md"],
                           "checks": ["python3 -m unittest tests.test_piece1 passes"], "size": 40,
                           "files": ["umwayi/piece1.py", "tests/test_piece1.py"]}]}
        goal = self.started()
        gs.record_plan(self.root, goal, gp.parse_plan(json.dumps(plan).encode("utf-8")), "claude-guide",
                       when=self.when, now=self.clock())
        gs.approve_plan(self.root, goal, builder="claude-build", tester="kiro-test", guide="claude-guide", model="sonnet",
                        effort="high", task_budget_uu=30, goal_budget_uu=100, per_day=500, when=self.when, now=self.clock())
        out = self.run_task(goal, T1, [{"steps": [{"hook": BASH_LS, "exit_if_blocked": 2}], "spend": 2}])
        self.assertEqual((out.exit, out.state, out.reason, out.word), (2, "failed", "empty", "already_done"))
        self.assertEqual(self.children.started(), 1, "only the builder ran: no tester and no fix try")
        self.assertEqual(self.tries(goal), [])
        self.assertTrue(gl.close_satisfied(self.ctx(), goal, T1))
        self.assertEqual((self.record(goal)["state"], self.record(goal)["reason"]), ("merged", "observed"))

    def test_a_blocked_build_with_uncommitted_work_is_not_closed_as_already_done(self):
        (self.root / "tests").mkdir(exist_ok=True)
        (self.root / "tests" / "test_piece1.py").write_text(
            "import unittest\n\n\nclass Piece1Test(unittest.TestCase):\n    def test_piece1(self):\n        self.assertEqual(1 + 1, 2)\n",
            encoding="utf-8")
        (self.root / "umwayi" / "piece1.py").write_text("x = 1\n", encoding="utf-8")
        rs.git(self.root, "add", "tests/test_piece1.py", "umwayi/piece1.py")
        rs.git(self.root, "commit", "-q", "-m", "the files of the task are already there")
        plan = {"tasks": [{"goal": "Do the numbered piece of work number 1 now.", "context": ["umwayi/notes.md"],
                           "checks": ["python3 -m unittest tests.test_piece1 passes"], "size": 40,
                           "files": ["umwayi/piece1.py", "tests/test_piece1.py"]}]}
        goal = self.started()
        gs.record_plan(self.root, goal, gp.parse_plan(json.dumps(plan).encode("utf-8")), "claude-guide",
                       when=self.when, now=self.clock())
        gs.approve_plan(self.root, goal, builder="claude-build", tester="kiro-test", guide="claude-guide", model="sonnet",
                        effort="high", task_budget_uu=30, goal_budget_uu=100, per_day=500, when=self.when, now=self.clock())
        steps = [{"write": "umwayi/piece1.py", "text": "x = 2\n"}, {"hook": BASH_LS, "exit_if_blocked": 2}]
        out = self.run_task(goal, T1, [{"steps": steps, "spend": 2}])
        self.assertEqual((out.exit, out.state, out.reason, out.word), (2, "failed", "builder", "tool_blocked_by_rule"))
        self.assertEqual(self.children.started(), 1, "the uncommitted work keeps the task for a fix try")
        self.assertFalse(gl.close_satisfied(self.ctx(), goal, T1))


class LoopStartsTheFixTryTests(cs.CmdCase):
    def setUp(self):
        super().setUp()
        no_claim(self)
        (self.root / "rules.yaml").write_text(RULES, encoding="utf-8")

    def test_the_loop_starts_one_fix_try_by_itself_after_a_read_only_block(self):
        goal = self.g_approved()
        code = self.call("run", goal, scripts=[{"steps": [{"hook": BASH_LS, "exit_if_blocked": 2}], "spend": 2}])
        self.assertEqual((code, self.task_state(goal)), (2, ("failed", "builder")), self.err)
        prompt = self.root.parent / "loop-fix-prompt.txt"
        scripts = [{"steps": [{"prompt_to": str(prompt)}] + rs.builder_steps(goal, T1), "spend": 1},
                   {"steps": rs.tester_steps(), "spend": 1},
                   {"steps": rs.check_steps(), "spend": 1}]
        goalloop.run_loop(self.ctx(scripts), goal, 1, 2, lambda s: None)
        self.assertEqual(self.task_state(goal), ("in review", "checked"), self.out + self.err)
        self.assertTrue(any("Fix try 1 of 3 starts by itself" in line for line in self.out), self.out)
        self.assertIn(gf.READ_ONLY_FORM, prompt.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
