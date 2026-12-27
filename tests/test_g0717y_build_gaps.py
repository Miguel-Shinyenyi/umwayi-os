"""G-0717y: build gaps of e2e44 (E44-03, 04, 07, 09, 10, 15, 16, 19). Each test fails on a git archive of main and passes with the change.
Fakes and scratch roots only: no helper, no network. (E44-05, 06, 08, 12 and 14 are pinned in the modules that own those lines:
tests/test_g0333_helper_sessions.py, tests/test_g0716v_siblings.py, tests/test_g0481_judge_timeout.py, tests/test_g0716p_loop_gaps.py.)"""
from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from umwayi import aiderbedrock, gapfeed, giveup, goalpacket as gp, goalrun as gr, goalstate as gs, taskqueue

MODEL = "openai.gpt-oss-20b-1:0"
RULES = ("rules:\n  - id: oc-build-no-chain\n    title: t\n    text: x\n    cause: c\n    verdict: no\n"
         "    matchers:\n      platform: opencode\n      type: tool_shell\n")
MINE, OTHER = "a" * 16, "b" * 16


def block():
    return NS(source=gr.BLOCK_SOURCE, added="Rule oc-build-no-chain gave No; action type: tool_shell; command word: ls", checked="rules matched: oc-build-no-chain")


class E4407CommitLeavesStrayOut(unittest.TestCase):
    """commit_now (the Q-r4 path) names the in scope paths when a stray one is in the tree."""

    def run_of(self, files):
        calls = []
        git = NS(status=lambda root, path: [("??", f) for f in files], count_ahead=lambda root, path, base: 0,
                 commit_for_builder=lambda root, path, branch: calls.append(("all", None)) or True,
                 commit_paths=lambda root, path, branch, paths: calls.append(("paths", list(paths))) or True)
        said = []
        run = NS(supervisor_commits=lambda: True, base="b", branch="br", builder_now=lambda: "u-aider", goal="G-0001", task="T-01",
                 packet=NS(files=("src/a.py",)), own=(), say=said.append, scope_files=lambda: ("src/a.py",))
        return gr._Run.commit_now(run, git, "wt", "root"), calls, said

    def test_a_stray_file_is_left_out_of_the_commit(self):
        got, calls, said = self.run_of(["src/a.py", "_test_block_form.py"])
        self.assertEqual((got, calls), (True, [("paths", ["src/a.py"])]))  # old code: [("all", None)]
        self.assertTrue(any("_test_block_form.py" in s and "left out" in s for s in said), said)

    def test_only_a_stray_file_commits_nothing(self):
        got, calls, _said = self.run_of(["_test_block_form.py"])
        self.assertEqual((got, calls), (False, []))

    def test_an_all_in_scope_tree_keeps_the_whole_tree_commit(self):
        got, calls, _said = self.run_of(["src/a.py"])
        self.assertEqual((got, calls), (True, [("all", None)]))


class E4403LearnsTheRealCap(unittest.TestCase):
    """The reader's refusal line may end before `, model X`: the builder's own model is the one that was refused."""

    def test_the_cap_is_learned_for_the_agents_model(self):
        with tempfile.TemporaryDirectory() as t:
            said = []
            run = NS(root=t, goal="G-0001", task="T-01", say=said.append, agent_of=lambda role: "u-bedrock-aider-gptoss20b")
            run.agent_model = lambda agent: gr._Run.agent_model(run, agent)
            reader = NS(out=["Bedrock proxy refused body: status 413, 514461 bytes, limit 512000 bytes Budget: run x reserved 600 UU"], tail=[], err_tail=[])
            agent = NS(model=None, models=(MODEL, "openai.gpt-oss-120b-1:0"))
            with mock.patch.object(gr.agents, "load", return_value=[]), mock.patch.object(gr.agents, "find", return_value=agent):
                gr._Run.learn_413(run, reader)
            self.assertEqual(aiderbedrock.learned_caps(t).get(MODEL), 512000 - 2461 - aiderbedrock.LEARN_MARGIN)
            line = [s for s in said if "Aider fit after the 413" in s][0]
            self.assertIn(MODEL, line)
            self.assertNotIn("0 bytes before, 0 bytes now", line)  # old code: `body cap of the model 0 bytes before, 0 bytes now`


class E4404LedgerWordOfOpencodeOnBedrock(unittest.TestCase):
    """The ledger books an OpenCode run on Bedrock as `bedrock`; the rule matcher says `opencode`. The entry is another run's."""

    def kept(self, platform, reserves):
        with tempfile.TemporaryDirectory() as t:
            Path(t, "rules.yaml").write_text(RULES, encoding="utf-8")
            with mock.patch.object(gr.budget, "parse_ledger", return_value=NS(reserves=reserves, settles={})):
                return gr.own_entries([block()], gr.run_mark(0, {MINE}, platform), t)

    def test_a_bedrock_aider_run_does_not_keep_the_block_of_an_opencode_bedrock_run(self):
        reserves = {MINE: NS(platform="bedrock-aider"), OTHER: NS(platform="bedrock")}
        self.assertEqual(self.kept("bedrock-aider", reserves), [])  # old code: [entry] (the Blame trace of e2e44, check e: yes, b: no)

    def test_with_only_aider_runs_the_entry_is_kept_as_before(self):
        reserves = {MINE: NS(platform="bedrock-aider"), OTHER: NS(platform="bedrock-aider")}
        self.assertEqual(len(self.kept("bedrock-aider", reserves)), 1)


class E4415OneGapRowForOneRefusal(unittest.TestCase):
    def feed(self, existing):
        with tempfile.TemporaryDirectory() as t:
            taskqueue_rows = {gapfeed.title("G-M0119", "T-01", "tool_blocked_by_rule")} if existing == "first" else set()
            with mock.patch.object(gapfeed.taskqueue, "find_open", side_effect=lambda root, kind, text: NS(id="Q-1") if text in taskqueue_rows else None), \
                    mock.patch.object(gapfeed, "closed_gap", return_value=False), \
                    mock.patch.object(gapfeed.taskqueue, "add_row", return_value=(NS(id="Q-9"), True)) as add:
                got = gapfeed.feed_rule_block(t, "G-M0119", "T-01", "d")
            return got, add.called

    def test_the_second_producer_adds_no_row_when_the_first_has_one(self):
        self.assertEqual(self.feed("first"), (None, False))  # old code: Q-9 (Q-M0455 beside Q-M0454)

    def test_with_no_first_row_the_row_is_added(self):
        self.assertEqual(self.feed(None), ("Q-9", True))


class E4419BriefLine(unittest.TestCase):
    def test_the_log_line_names_both_forms_and_does_not_end_at_need(self):
        line = giveup.LINE_BRIEF % "of the task card"
        self.assertFalse(line.endswith("NEED:"))
        self.assertIn("NEED: read PATH", line)
        self.assertIn("NEED: ask WHAT", line)

    def test_the_prompt_always_holds_the_whole_exit_line(self):
        self.assertIn(giveup.EXIT_LINE, giveup.ensure_exit("You must not touch the rules file.\n"))
        self.assertIn("NEED: ask WHAT", giveup.EXIT_LINE)


class E4409DeniedNamesTheFlag(unittest.TestCase):
    def test_codex_names_its_write_flag_and_the_matched_line(self):
        lines = ["working", "I could not edit a.py: write was denied by the sandbox"]
        text = gp.denied_text("codex", gp.denial_line(lines))
        self.assertIn("-s workspace-write", text)
        self.assertIn("write was denied by the sandbox", text)
        self.assertTrue(text.startswith(gp.HELPER_DENIED_TEXT))

    def test_an_unknown_platform_keeps_the_plain_text(self):
        self.assertEqual(gp.denied_text("claude-code", None), gp.HELPER_DENIED_TEXT)

    def test_every_listed_flag_is_one_that_routeplatform_gives_a_builder(self):
        from umwayi import routeplatform
        src = Path(routeplatform.__file__).read_text(encoding="utf-8")
        for flag in ("workspace-write", "--auto-approve", "--always-approve", "--yolo", "--force"):
            self.assertIn(flag, src)


class E4410UnclearCause(unittest.TestCase):
    def run_of(self, tester, seconds, guide="u-guide", builder="u-b"):
        roles = {"tester": tester, "guide": guide, "builder": builder}
        return NS(goal="G-M0154", task="T-01", packet=NS(checks=["a", "b", "c"]), agent_of=lambda r: roles[r])

    def test_the_line_names_the_checks_the_reason_and_the_short_run(self):
        run = self.run_of("u-codex", 35)
        run.__dict__["_last_run"] = {"tester": (35.2, None)}
        line = gr._Run.unclear_cause_line(run, [(1, "pass", "ok"), (2, "unclear", "the test command is not named in the task"), (3, "pass", "ok")])
        self.assertIn("1 of 3 check(s) unclear (check 2)", line)
        self.assertIn("the test command is not named", line)
        self.assertIn("ran 35 s, too short", line)

    def test_a_tester_that_is_the_guide_is_said_not_independent(self):
        run = self.run_of("u-guide", 120)
        run.__dict__["_last_run"] = {"tester": (120.0, None)}
        line = gr._Run.unclear_cause_line(run, [(1, "unclear", "")])
        self.assertIn("same helper as the guide", line)
        self.assertIn("no reason given", line)
        self.assertNotIn("too short", line)


class E4416AskRuleWords(unittest.TestCase):
    def test_both_lines_say_the_same_rule(self):
        self.assertIn(gs.ASK_RULE_WORDS, gs.RENEWED_LINE)
        from umwayi import goalloop
        src = Path(goalloop.__file__).read_text(encoding="utf-8")
        self.assertIn("gs.ASK_RULE_WORDS", src)
        self.assertNotIn("then it is denied as before", src)  # old text: the loop promised a denial that the renewal comes before
        self.assertIn("renewed once", gs.ASK_RULE_WORDS)
        self.assertIn("deadline_passed", gs.ASK_RULE_WORDS)
        self.assertIn("twice", gs.RENEWED_END_LINE)


if __name__ == "__main__":
    unittest.main()
