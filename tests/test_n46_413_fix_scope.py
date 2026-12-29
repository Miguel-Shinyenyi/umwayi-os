"""N-46 (e2e56: G-M0200, G-M0207 and G-M0211 halted after three tries each; e2e57 G-M0211 parked as rules_said_ask). Fakes only.

A1 a Bedrock Aider agent whose body cap cannot hold the task's files is not drawn as builder (`aiderbedrock.holds_files`, `_Run.body_too_small`, `redraw_benched`).
A2 a 413 that taught a smaller cap is a free restart even when another agent was refused before (e2e56 line 881: the qwen-coder 413 counted as try 2).
A3 a 413 that taught nothing, with another agent, still counts as before (`tests.test_g0713c_try_economy` pins it).
B  the fix brief names the task's files when a try was refused with fix_scope and no path was recorded (a fix_scope try of an old log)."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from tests.test_g0710a_already_done import LOGGED, Idle, satisfied
from umwayi import aiderbedrock, goalfix as gf, goalrun as gr, roleseats

GPT120, QWEN = "openai.gpt-oss-120b-1:0", "qwen.qwen3-coder-next"


def tree(size):
    root = Path(tempfile.mkdtemp())
    (root / "umwayi").mkdir()
    (root / "umwayi" / "big.py").write_text("x" * size)
    (root / "umwayi" / "small.py").write_text("y" * 10)
    return root


def row(name, platform, model=None):
    return NS(name=name, platform=platform, provider=None, model=model or name, models=(), aliases=(), kinds=None, writes=True, timeout_minutes=120)


class HoldsFiles(unittest.TestCase):
    def test_the_cap_of_gptoss120b_cannot_hold_a_677_kb_file_and_qwen_can(self):
        wt = tree(677233)
        root = Path(tempfile.mkdtemp())
        self.assertEqual(aiderbedrock.cap_of(root, GPT120), 512000)
        self.assertFalse(aiderbedrock.holds_files(root, GPT120, wt, ["umwayi/big.py"]))
        self.assertTrue(aiderbedrock.holds_files(root, QWEN, wt, ["umwayi/big.py"]))

    def test_a_folder_a_missing_file_and_a_small_file_add_nothing_or_little(self):
        wt = tree(677233)
        root = Path(tempfile.mkdtemp())
        self.assertTrue(aiderbedrock.holds_files(root, GPT120, wt, ["umwayi/", "umwayi/gone.py", "umwayi/small.py"]))

    def test_an_unreadable_tree_keeps_the_agent(self):
        self.assertTrue(aiderbedrock.holds_files(tempfile.mkdtemp(), GPT120, "/nonexistent-n46", ["a.py"]))


class DrawSkipsSmallCaps(unittest.TestCase):
    def redraw(self, name, free):
        wt = tree(677233)
        root = Path(tempfile.mkdtemp())
        rows = [row("u-gpt120", "bedrock-aider", GPT120), row("u-qwen", "bedrock-aider", QWEN), row("u-other", "vibe"), row("u-b", "opencode")]
        said = []
        stub = NS(root=root, goal="G-M0211", task="T-01", say=said.append, env=NS(now=lambda: 1000), canon=lambda n: n, worktree=wt,
                  g={"builder": name, "tester": "u-t", "guide": "u-g"}, agent_of=lambda r: name, packet=NS(size=60, files=["umwayi/big.py"]))
        with mock.patch.object(gr.agents, "load", return_value=rows), mock.patch.object(gr, "_goal_judge_names", return_value=[]), \
                mock.patch.object(roleseats, "not_ready", return_value={}), mock.patch.object(roleseats, "draw_gone", return_value=set()), \
                mock.patch.object(roleseats, "eligible", return_value=free), mock.patch("umwayi.datarule.reads_user_text", return_value=True), \
                mock.patch.object(roleseats, "lru", side_effect=lambda r, k, names, helper_of: list(names)):
            return gr._Run.redraw_benched(stub, "builder", name), said

    def test_a_drawn_agent_with_a_small_cap_is_replaced_though_it_is_not_out(self):
        got, said = self.redraw("u-gpt120", ["u-gpt120", "u-qwen", "u-other"])
        self.assertEqual(got, "u-qwen", said)
        self.assertIn(gr.BODY_SMALL_WORD, "\n".join(said))

    def test_the_replacement_is_never_another_small_cap(self):
        got, said = self.redraw("u-gpt120", ["u-gpt120", "u-other"])
        self.assertEqual(got, "u-other", said)

    def test_an_agent_that_holds_the_files_stays(self):
        got, said = self.redraw("u-qwen", ["u-qwen", "u-other"])
        self.assertEqual(got, "u-qwen")
        self.assertEqual(said, [])

    def test_a_non_aider_agent_is_never_skipped(self):
        got, _ = self.redraw("u-other", ["u-other"])
        self.assertEqual(got, "u-other")


class TaughtCapIsFree(Idle):
    """e2e56 G-M0211: gpt-oss-120b (free), then qwen-coder (counted as try 2, the cap went 1024000 to 996706)."""

    def try_once(self, goal):
        with satisfied():
            return self.idle_try(goal, [{"print": LOGGED}, {"print": LOGGED}, {"exit": 0}])

    def test_a_second_refusal_that_taught_a_smaller_cap_is_not_counted(self):
        goal = self.builder_failed_task()
        with mock.patch.object(gr._Run, "proxy_body_agents", return_value=["u-another-agent"]), mock.patch("umwayi.roleseats.mark_body_refused", return_value=True), \
                mock.patch.object(gr._Run, "agent_model", return_value=QWEN), mock.patch.object(aiderbedrock, "learn_cap", return_value=True):
            o = self.try_once(goal)
        self.assertEqual(o.word, "proxy_body", o)
        self.assertEqual(gf.failed_tries(self.events(goal)), 0, "the refusal taught a smaller cap: no counted try")
        self.assertIn("this try is NOT counted", "\n".join(self.out))

    def test_a_second_refusal_that_taught_nothing_still_counts(self):
        goal = self.builder_failed_task()
        with mock.patch.object(gr._Run, "proxy_body_agents", return_value=["u-another-agent"]), mock.patch("umwayi.roleseats.mark_body_refused", return_value=True), \
                mock.patch.object(aiderbedrock, "learn_cap", return_value=False):
            self.try_once(goal)
        self.assertEqual(gf.failed_tries(self.events(goal)), 1)
        self.assertIn("taught no smaller cap: this try is counted", "\n".join(self.out))


class FixScopeBrief(unittest.TestCase):
    def test_a_fix_scope_line_names_the_task_files_even_with_no_path(self):
        lines = gf.history_lines([(1, "fix_scope", None)], (), (), ("umwayi/a.py", "tests/test_a.py"))
        text = "\n".join(lines)
        self.assertIn("umwayi/a.py", text)
        self.assertIn("tests/test_a.py", text)


if __name__ == "__main__":
    unittest.main()
