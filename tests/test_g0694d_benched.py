"""G-0694d (e2e 35: S3-05, S1-06, S2-07, S3-06, S2-09, S3-07, S3-13): a builder or tester with a live bench mark is not started, the Aider
output shows its last lines, the supervisor commits only what a builder left, and the exit line of a helper names the helper's own words.
Fakes only: no helper, no network, no subprocess. Every time is real or injected."""
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from umwayi import aiderbedrock, goalfix, goalrun as gr, roleseats

NOW = int(time.time())


def row(name, platform):
    return NS(name=name, platform=platform, writes=True)


class Redraw(unittest.TestCase):
    """`_Run.redraw_benched`: the start reads the marks the draw reads."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.said = []
        self.rows = [row("u-aider", "bedrock-aider"), row("u-b-build", "opencode"), row("u-agy", "antigravity"), row("u-t2", "codex")]

    def stub(self, builder="u-aider", tester="u-agy"):
        return NS(root=self.root, goal="G-M0085", task="T-01", say=self.said.append, env=NS(now=lambda: NOW), canon=lambda n: n,
                  g={"builder": builder, "tester": tester, "guide": "u-guide"}, agent_of=lambda role: builder if role == "builder" else tester)

    def go(self, role, name, ready, **kw):
        stub = self.stub(**kw)
        with mock.patch.object(gr.agents, "load", return_value=self.rows), \
                mock.patch.object(gr, "_goal_judge_names", return_value=[]), \
                mock.patch.object(roleseats, "eligible", return_value=ready), \
                mock.patch("umwayi.datarule.reads_user_text", return_value=True), \
                mock.patch.object(roleseats, "lru", side_effect=lambda root, kind, names, helper_of: list(names)):
            return gr._Run.redraw_benched(stub, role, name), stub

    def test_a_builder_out_for_four_hours_is_not_started_again(self):  # S1-06, S3-05
        roleseats.mark_out(self.root, "u-aider", until=NOW + 4 * 3600, now=NOW)
        got, stub = self.go("builder", "u-aider", ["u-aider", "u-b-build"])
        self.assertEqual(got, "u-b-build")
        self.assertEqual(stub.__dict__["_limit_agents"]["builder"], "u-b-build")
        self.assertTrue(stub.__dict__["_seat_changed"])
        self.assertEqual(len(self.said), 1)
        self.assertIn("the builder u-aider of goal G-M0085 task T-01 is not drawn", self.said[0])
        self.assertIn("u-b-build takes the builder work. No try is counted.", self.said[0])

    def test_the_mark_of_the_no_change_note_is_the_one_the_start_reads(self):  # S2-07: the note writes it, the start must read it
        said = []
        res = NS(code=0, reader=NS(tail=["Aider v0.86.2"], out=["Aider v0.86.2"], err_tail=[]))
        fake = NS(goal="G-M0085", task="T-01", say=said.append, keep_why=lambda lines: None, builder_now=lambda: "u-aider",
                  supervisor_commits=lambda: True)
        fake.__dict__["_last_run"] = {"builder": (100, res)}
        git = NS(status=lambda root, path: [])
        gr._Run.note_fast_no_commit(fake, git, "wt", str(self.root))
        # G-0698: the note writes its mark with the real clock; NOW is the import time, which can be minutes before this test runs on CI
        begun = int(time.time())
        self.assertIn("u-aider", roleseats.out_today(self.root, now=begun + 3 * 3600))
        self.assertNotIn("u-aider", roleseats.out_today(self.root, now=int(time.time()) + 4 * 3600 + 60))
        got, _stub = self.go("builder", "u-aider", ["u-b-build"])
        self.assertEqual(got, "u-b-build")

    def test_an_unmatched_tool_swap_holds_five_minutes_and_the_draw_respects_it(self):  # S3-13; G-0703a (Q-1436): no vote can resolve it, so the builder is swapped out for RULE_SWAP_S, not 4 hours
        stub = self.stub(builder="u-b-build")
        stub.builder_words = lambda: ("u-b-build", "opencode")
        stub.env = NS(now=lambda: NOW)
        gr._Run.bench_unmatched_builder(stub, {"type": "tool_other", "tool": "write_channel_commentary", "answer": "Ask me first"})
        self.assertIn("(tool write_channel_commentary)", self.said[0])
        self.assertIn("platform opencode", self.said[0])
        self.assertIn("swaps to the next builder now (this builder is out for 5 minutes only)", self.said[0])
        self.assertIn("u-b-build", roleseats.out_today(self.root, now=NOW + gr.RULE_SWAP_S - 5))
        self.assertNotIn("u-b-build", roleseats.out_today(self.root, now=NOW + gr.RULE_SWAP_S + 5))
        self.said.clear()
        got, _s = self.go("builder", "u-b-build", ["u-aider"], builder="u-b-build")
        self.assertEqual(got, "u-aider")

    def test_a_tester_that_is_not_signed_in_is_not_started(self):  # S3-06, S2-09
        roleseats.mark_not_ready(self.root, "u-agy", "sign_in", now=NOW, cli="antigravity", home=str(self.root))
        got, stub = self.go("tester", "u-agy", ["u-agy", "u-t2"])
        self.assertEqual(got, "u-t2")
        self.assertEqual(stub.__dict__["_limit_agents"]["tester"], "u-t2")
        self.assertIn("not signed in", self.said[0])

    def test_a_helper_out_of_free_usage_takes_its_builders_with_it(self):  # S3-06: grok and cursor
        roleseats.mark_helper(self.root, "antigravity", until=NOW + 3600, now=NOW)
        with mock.patch.object(gr.agents, "load", return_value=self.rows):
            self.assertIn("u-agy", roleseats.out_today(self.root, now=NOW + 1))
        got, _stub = self.go("builder", "u-agy", ["u-b-build"], builder="u-agy")
        self.assertEqual(got, "u-b-build")

    def test_nobody_ready_keeps_the_name_and_says_so(self):
        roleseats.mark_out(self.root, "u-aider", until=NOW + 3600, now=NOW)
        got, _stub = self.go("builder", "u-aider", ["u-aider"])
        self.assertEqual(got, "u-aider")
        self.assertIn("no other agent is ready for the builder role", self.said[0])

    def test_an_agent_with_no_mark_and_the_guide_role_are_left_alone(self):
        got, _stub = self.go("builder", "u-aider", ["u-b-build"])
        self.assertEqual(got, "u-aider")
        self.assertEqual(self.said, [])
        roleseats.mark_out(self.root, "u-aider", until=NOW + 3600, now=NOW)
        got, _stub = self.go("guide", "u-aider", ["u-b-build"])
        self.assertEqual(got, "u-aider")


class AiderOutput(unittest.TestCase):
    def test_the_output_keeps_its_lines_so_the_last_ones_reach_the_log(self):  # S2-07
        text = "Aider v0.86.2\nModel: x with whole edit format\nGit repo: .git with 2,543 files\nWarning: large\nThe reply had no file block\nTokens: 1k sent, 80 received.\n"
        shown = aiderbedrock.shown(text, "/work/wt")
        self.assertEqual(shown.splitlines()[-1], "Tokens: 1k sent, 80 received.")
        self.assertEqual(len(shown.splitlines()), 6)
        self.assertEqual(gr._helper_last_words(NS(tail=shown.splitlines(), out=[])),
                         "Warning: large / The reply had no file block / Tokens: 1k sent, 80 received.")

    def test_a_secret_is_still_redacted(self):
        shown = aiderbedrock.shown("ok\npassword: hunter2xyz\nmail a@example.com\n", "/w")
        self.assertNotIn("hunter2xyz", shown)
        self.assertNotIn("a@example.com", shown)


class SupervisorCommit(unittest.TestCase):
    """The supervisor commits what an Aider builder left (it runs --no-auto-commits). With nothing left there is nothing to commit."""

    def run_commit(self, changed):
        calls = []
        git = NS(status=lambda root, path: [("M", "f.py")] if changed else [], count_ahead=lambda root, path, base: 0,
                 commit_for_builder=lambda root, path, branch: calls.append(branch) or True)
        fake = NS(supervisor_commits=lambda: True, base="b", branch="br", builder_now=lambda: "u-aider")
        return gr._Run.commit_now(fake, git, "wt", "root"), calls

    def test_edited_files_are_committed_by_umwayi(self):
        self.assertEqual(self.run_commit(True), (True, ["br"]))

    def test_an_aider_run_that_edited_nothing_has_nothing_to_commit(self):
        self.assertEqual(self.run_commit(False), (False, []))

    def test_the_aider_route_is_one_the_supervisor_commits_for(self):
        self.assertTrue(gr.cannot_commit_itself(NS(platform="bedrock-aider", writes=True)))


class HermesExit(unittest.TestCase):
    def line(self, tail, err=()):
        root = Path(tempfile.mkdtemp())
        return goalfix.exit_cause_lines(root, "G-M0083", "T-01", "builder", "u-hermes-build", "agent_exit_2", 2, tail, False, err)[0]

    def test_the_helpers_own_last_lines_replace_umwayis_exit_line(self):  # S3-07
        got = self.line(["hermes: no provider is configured", "set HERMES_MODEL", "Agent u-hermes-build exited with code 1 (exit 2).",
                         "Budget: run abc settled, declared 1 UU (1 micros)."])
        self.assertIn("last line: hermes: no provider is configured / set HERMES_MODEL", got)
        self.assertIn("exit cause: helper_exit_1", got)
        self.assertNotIn("last line: Agent u-hermes-build exited", got)

    def test_the_error_lines_are_used_when_the_helper_printed_nothing_else(self):
        got = self.line(["Agent u-hermes-build exited with code 1 (exit 2)."], err=["Traceback (most recent call last):", "ValueError: no model"])
        self.assertIn("/ ValueError: no model", got)  # the redaction keeps plain words only
        self.assertNotIn("last line: Agent u-hermes-build exited", got)

    def test_only_umwayis_line_keeps_the_old_text(self):
        got = self.line(["Agent u-hermes-build exited with code 1 (exit 2)."])
        self.assertIn("last line: Agent u-hermes-build exited with code 1 (exit 2).", got)


if __name__ == "__main__":
    unittest.main()
