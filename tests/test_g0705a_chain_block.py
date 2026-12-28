"""G-0705a (e2e37 E37-05, E37-06, E37-07): a chained shell call that a No rule refuses.

E37-06: the gate reason that the helper reads names the allowed form (the real Claude Code hook, a planted root with the owner's
`builder-no-chain` and `oc-build-no-chain` rules copied in text), and the builder card says the allowed form first.
E37-07: a fix try that a No rule block ended, with no check run, is not counted in shadow mode (and is counted outside it); the next packet
carries the refused call and the allowed form; the free restarts of PR 574 bound it.
E37-05: the swap line prints once for one block.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_blocked import RULES as KIRO_RULES
from tests.goal.test_fix_try_runner import FixCase, T1
from umwayi import goalfix as gf, goallog, goalrun as gr, goalstate as gs


def fix_builder(n, files=None, extra=()):
    """A good fake builder of a fix try: changes the packet's code file (so there is a commit), keeps its status file.
    G-M0164: status=None so the status part is not written to docs-parts/, which is outside the packet's files."""
    return rs.builder_steps(files=files if files is not None else {"umwayi/piece1.py": f"x = {n + 1}\n"}, status=None, extra=extra)

REPO = Path(__file__).resolve().parents[1]
HOOK = REPO / "adapters" / "claude_code" / "hook.py"
CHAIN = {"tool_name": "execute_bash", "tool_input": {"command": "cd x && ls"}}
CHAIN_RULE = """  - id: kiro-no-chain
    title: A shell command runs one command only
    text: A shell command may not chain, pipe or redirect.
    verdict: no
    matchers:
      type: tool_execute_bash
      input_command__contains: ["&&", "|", ";"]
"""
OWNER_RULES = """rules:
  - id: builder-no-chain
    title: A builder shell command runs one command only
    text: A shell command in a goal worktree may not chain, pipe, run in the background, substitute or redirect.
    cause: A chain character would let a second command ride on an allowed one.
    verdict: no
    matchers:
      platform: claude-code
      type: tool_bash
      cwd__prefix: %s
      command__contains: ["&", ";", "|", "`", "$(", ">"]
"""


class TheGateReasonNamesTheAllowedForm(unittest.TestCase):
    def setUp(self):
        self.root = Path(os.path.realpath(tempfile.mkdtemp()))
        self.wt = self.root / "wt"
        self.wt.mkdir()
        (self.root / "rules.yaml").write_text(OWNER_RULES % self.wt, encoding="utf-8")

    def hook(self, command):
        data = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(self.wt)}
        p = subprocess.run([sys.executable, str(HOOK), "--root", str(self.root), "--umwayi-src", str(REPO)], input=json.dumps(data),
                           capture_output=True, text=True, timeout=60)
        return json.loads(p.stdout)["hookSpecificOutput"]

    def test_a_chain_is_denied_with_the_allowed_form_and_not_with_ask_the_owner(self):
        for command in ("cd x && ls", "grep a f | head"):
            out = self.hook(command)
            self.assertEqual(out["permissionDecision"], "deny")
            reason = out["permissionDecisionReason"]
            self.assertIn("rule builder-no-chain", reason)
            self.assertIn("Allowed next: one command per call, no && ; | > or cd (you are in the worktree)", reason)
            self.assertNotIn("ask the owner to do it", reason)

    def test_a_plain_call_is_not_denied_by_the_chain_rule(self):
        out = self.hook("ls x")
        self.assertNotIn("builder-no-chain", out["permissionDecisionReason"])


class TheBuilderCardAndTheForm(unittest.TestCase):
    def test_the_card_names_the_allowed_form_and_the_refused_examples(self):
        self.assertTrue(gr.BUILDER_ONE_COMMAND.startswith("Run one shell command at a time"))
        for word in ("no `cd`", "`cd x && ls`", "`grep a f | head`", "read tool", "search tool"):
            self.assertIn(word, gr.BUILDER_ONE_COMMAND)

    def test_a_chain_block_has_a_form_and_another_block_has_none(self):
        chain = {"rule": "oc-build-no-chain", "answer": "No", "type": "tool_shell", "command": "cd"}
        self.assertIn("The call `cd` was refused", gf.block_form(chain))
        self.assertIn("no `cd`", gf.block_form(chain))
        self.assertEqual(gf.block_form({"rule": "kiro-no-delete", "answer": "No", "type": "tool_delete_file"}), "")
        self.assertEqual(gf.block_form({"rule": "builder-no-chain", "answer": "Ask me first", "type": "tool_bash"}), gf.ASK_FORM)  # G-0716o: an ask has its own form

    def test_the_slice_line_names_the_allowed_form(self):
        from umwayi import goal
        events = [{"kind": gf.FIX_TRY_KIND, "data": {"try_n": 1, "result": "failed", "cause": "tool_blocked_by_rule",
                                                     "blocked": {"rule": "builder-no-chain", "answer": "No", "type": "tool_bash", "command": "grep"}}}]
        (line,) = goal._fix_blocked_line("Fix try 1", events, 1)
        self.assertIn("the builder was told the allowed form, one command per call with no cd", line)


class TheSwapLineIsSaidOnce(unittest.TestCase):
    def test_after_block_and_the_move_say_it_once_for_one_block(self):
        said = []
        root = Path(os.path.realpath(tempfile.mkdtemp()))
        stub = NS(root=root, goal="G-M0083", task="T-01", say=said.append, env=NS(now=lambda: 7000), builder_words=lambda: ("u-oc", "opencode"))
        b = {"rule": "oc-build-no-chain", "answer": "No", "type": "tool_shell", "command": "cd"}
        with mock.patch("umwayi.gapfeed.shadow_on_root", return_value=True):
            gr._Run.swap_on_rule_block(stub, b)
            gr._Run.swap_on_rule_block(stub, b)
            self.assertEqual(len(said), 1)
            gr._Run.swap_on_rule_block(stub, dict(b, command="grep"))  # another call is another line
        self.assertEqual(len(said), 2)


class AChainBlockIsNotAFailedTry(FixCase):
    def setUp(self):
        super().setUp()
        self._saved_claim = os.environ.pop("UMWAYI_CLAIM", None)
        self.addCleanup(lambda: os.environ.update({"UMWAYI_CLAIM": self._saved_claim}) if self._saved_claim else None)
        (self.root / "rules.yaml").write_text(KIRO_RULES + CHAIN_RULE, encoding="utf-8")
        p = mock.patch("umwayi.gapfeed.shadow_on_root", return_value=True)
        p.start()
        self.addCleanup(p.stop)

    def failed_task(self):
        # G-M0164: the default builder_steps writes a status part to docs-parts/, which is outside the packet's
        # files and fails the scope check in this environment. Use status=None to write only the packet's files.
        goal = self.approved(n=1)
        out = self.run_task(goal, T1, [{"steps": rs.builder_steps(status=None), "spend": 2},
                                       {"steps": rs.tester_steps(("fail",)), "spend": 1}])
        self.assertEqual((out.state, out.reason), ("failed", "tests"))
        return goal

    def in_review_task(self):
        # G-M0164: same status=None fix as failed_task.
        goal = self.approved(n=1)
        out = self.run_task(goal, T1, [{"steps": rs.builder_steps(status=None), "spend": 2},
                                       {"steps": rs.tester_steps(), "spend": 1},
                                       {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual(out.state, "in review")
        return goal

    def blocked_try(self):
        return self.fix(self.goal, [{"steps": [{"hook": CHAIN, "exit_if_blocked": 2}], "spend": 1}])

    def kinds(self):
        return [e["kind"] for e in self.events(self.goal) if e["kind"] in (gf.FIX_TRY_KIND, goallog.BLOCK_FREE_KIND, goallog.FREE_RESTART_KIND)]

    def test_a_blocked_try_is_not_counted_and_the_next_packet_names_the_form(self):
        self.goal = self.failed_task()
        out = self.blocked_try()
        self.assertEqual((out.state, out.word), ("failed", "tool_blocked_by_rule"))
        self.assertEqual(self.tries(self.goal), [])
        self.assertEqual(gf.failed_tries(self.events(self.goal)), 0)
        self.assertEqual(self.kinds(), [goallog.BLOCK_FREE_KIND, goallog.FREE_RESTART_KIND])
        said = "\n".join(self.out)
        self.assertIn("ended on a call that rule kiro-no-chain refused and no check ran, so it is NOT counted", said)
        self.assertIn("free restarts 1 of 3 (tool_blocked_by_rule), this try is not counted.", said)
        lines = gf.free_block_lines(self.events(self.goal))
        self.assertIn("Blocked: rule kiro-no-chain gave No for action type tool_execute_bash, command word cd.", "\n".join(lines))
        self.assertIn("Run one command per call", "\n".join(lines))
        seen = []
        real = gr.fix_builder_prompt
        with mock.patch.object(gr, "fix_builder_prompt", lambda *a, **k: seen.append(real(*a, **k)) or seen[-1]):
            ran = self.fix(self.goal, [{"steps": fix_builder(1), "spend": 1}, {"steps": rs.tester_steps(), "spend": 1}, {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual(ran.state, "in review")
        prompt = seen[0]
        self.assertIn("An earlier try ended on a refused call, and no check ran", prompt)
        self.assertIn("no `cd` (your working folder is already the task worktree)", prompt)
        self.assertEqual(self.tries(self.goal), [(1, "passed")])  # the passed try is still try 1: the block took none of the three

    def test_the_free_restarts_bound_it_and_the_fourth_block_counts(self):
        self.goal = self.failed_task()
        for _ in range(gr.FREE_RESTARTS):
            self.blocked_try()
        self.assertEqual(self.tries(self.goal), [])
        self.blocked_try()
        self.assertEqual(self.tries(self.goal), [(1, "failed")])
        self.assertEqual(gf.failed_tries(self.events(self.goal)), 1)
        self.assertIn(f"free restarts {gr.FREE_RESTARTS} of {gr.FREE_RESTARTS} (tool_blocked_by_rule), this try is counted.", "\n".join(self.out))

    def test_a_task_in_review_keeps_its_tries_too(self):
        self.goal = self.in_review_task()
        out = self.blocked_try()
        self.assertEqual((out.state, out.word), ("in review", "tool_blocked_by_rule"))
        self.assertEqual(self.tries(self.goal), [])
        self.assertEqual(gf.failed_tries(self.events(self.goal)), 0)

    def test_outside_shadow_mode_a_block_still_counts(self):
        self.goal = self.failed_task()
        with mock.patch("umwayi.gapfeed.shadow_on_root", return_value=False):
            self.blocked_try()
        self.assertEqual(self.tries(self.goal), [(1, "failed")])

    def test_a_block_by_an_ask_is_not_free_outside_shadow_mode(self):
        # G-0716o (E42-08): the old test said an ask was never free. A NAMED rule that asks is now free in shadow mode (nobody answers it, no check ran),
        # see tests/test_g0716o_e42.py. Outside shadow mode the ask keeps its old path and counts as a failed try, as this test always proved.
        self.goal = self.failed_task()
        with mock.patch("umwayi.gapfeed.shadow_on_root", return_value=False):
            self.fix(self.goal, [{"steps": [{"hook": {"tool_name": "execute_bash", "tool_input": {"command": "curl x"}}, "exit_if_blocked": 2}], "spend": 1}])
        self.assertEqual(self.tries(self.goal), [(1, "failed")])


if __name__ == "__main__":
    unittest.main()
