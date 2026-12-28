"""E37-09 (g0707b, e2e37 10:44:03): an OpenCode `execute` call (Code Mode, JavaScript in `code`) that holds `;`, `|` or `&&` hits the chain No rule.
The advice that followed said `no cd, one command per call`, which does not fit code mode, and the free restart hid the repeat.
Real stdio hook with the chain rule text; the packet form; the free restart count and the 4th block that counts."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_blocked import RULES as KIRO_RULES
from tests.goal.test_fix_try_runner import FixCase, T1
from umwayi import goalfix as gf, goalrun as gr

REPO = Path(__file__).resolve().parents[1]
HOOK = REPO / "adapters" / "stdio" / "hook.py"
OC_CHAIN = """rules:
  - id: oc-build-no-chain
    title: A builder shell command runs one command only
    text: A shell command may not chain, pipe or redirect.
    verdict: no
    matchers:
      platform: opencode
      type: tool_shell
      input_command__contains: ["&&", "|", ";"]
"""
EXECUTE = {"tool_name": "execute", "tool_input": {"code": "const a = 1; const b = [1].map(x => x | 0)"}}


class TheGateAdviceFitsAnExecuteCall(unittest.TestCase):
    def setUp(self):
        self.root = Path(os.path.realpath(tempfile.mkdtemp()))
        (self.root / "rules.yaml").write_text(OC_CHAIN, encoding="utf-8")

    def hook(self, data):
        p = subprocess.run([sys.executable, str(HOOK), "--platform", "opencode", "--root", str(self.root), "--umwayi-src", str(REPO)],
                           input=json.dumps(data), capture_output=True, text=True, timeout=60)
        return json.loads(p.stdout)["reason"]

    def test_an_execute_call_is_told_it_is_the_execute_tool_and_the_allowed_form(self):
        reason = self.hook(EXECUTE)
        self.assertIn("rule oc-build-no-chain", reason)
        # G-0708n1 shortened the step to fit the 100 character refusal shape rule.
        self.assertIn("Allowed next: `execute` code may not chain (&& ; | >)", reason)
        self.assertIn("use read and search tools, or one shell command per call", reason)
        self.assertNotIn("no cd", reason)

    def test_a_shell_call_keeps_the_chain_advice(self):
        reason = self.hook({"tool_name": "shell", "tool_input": {"command": "cd x && ls"}})
        self.assertIn("rule oc-build-no-chain", reason)
        self.assertIn("Allowed next: one command per call, no && ; | > or cd", reason)


class ThePacketFormFitsAnExecuteCall(unittest.TestCase):
    def test_an_opencode_chain_block_form_also_names_the_execute_tool(self):
        b = {"rule": "oc-build-no-chain", "answer": "No", "type": "tool_shell", "command": "const"}
        form = gf.block_form(b)
        self.assertIn("If the call was the `execute` tool (Code Mode)", form)
        self.assertIn("one shell command per call", form)
        self.assertIn("no `cd`", form)  # the shell form stays

    def test_a_claude_code_chain_block_form_has_no_execute_sentence(self):
        b = {"rule": "builder-no-chain", "answer": "No", "type": "tool_bash", "command": "cd"}
        self.assertNotIn("`execute`", gf.block_form(b))


CHAIN_RULE = """  - id: kiro-no-chain
    title: A shell command runs one command only
    text: A shell command may not chain, pipe or redirect.
    verdict: no
    matchers:
      type: tool_execute_bash
      input_command__contains: ["&&", "|", ";"]
"""


class ARepeatedBlockIsCountedAndSaid(FixCase):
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

    def test_each_free_restart_says_which_one_and_the_fourth_block_counts(self):
        goal = self.failed_task()
        chain = {"tool_name": "execute_bash", "tool_input": {"command": "a | b"}}
        step = [{"steps": [{"hook": chain, "exit_if_blocked": 2}], "spend": 1}]
        for n in range(1, gr.FREE_RESTARTS + 1):
            self.fix(goal, step)
            self.assertIn(f"free restarts {n} of {gr.FREE_RESTARTS} (tool_blocked_by_rule), this try is not counted.", "\n".join(self.out))
        self.assertEqual(self.tries(goal), [])
        self.fix(goal, step)
        self.assertEqual(self.tries(goal), [(1, "failed")])
        self.assertIn(f"free restarts {gr.FREE_RESTARTS} of {gr.FREE_RESTARTS} (tool_blocked_by_rule), this try is counted.", "\n".join(self.out))


if __name__ == "__main__":
    unittest.main()
