"""G-0724b (e2e49): the judge of a pull request is given the description and the checks (Q-1811), an unclear reply is named in the log
(Q-1812), an unclear vote on green checks starts no fix try (Q-1809), and a judge that flips its code is replaced for the next ask (Q-1815)."""
import contextlib
import io
import unittest
from unittest import mock

from deploy import panelstep, shadow
from tests import test_panelstep as tp
from tests.test_panel import line
from umwayi import panel

PROSE = "I looked at the change and I am not sure what to say about it, it is a bit odd overall."
CHECKS = [{"name": "tests / result", "status": "COMPLETED", "conclusion": "SUCCESS"},
          {"name": "lint", "status": "COMPLETED", "conclusion": "SUCCESS"}]


class PromptTests(unittest.TestCase):
    def facts(self, body, checks=CHECKS):
        return {"title": "Add the thing", "body": body, "checks": checks}

    def test_the_prompt_carries_the_body_the_checks_and_the_ci_state_inside_the_cap(self):
        body = "Why: it fixes x.\n\nBuilt-by: umwayi-os goal G-0001 task T-01\n"
        packet = {"packet": {"checks": ["the file a.py exists", "a test covers b"], "files": ["a.py", "tests/test_a.py"]}}
        with mock.patch("umwayi.goalstate.read_task", return_value=packet):
            info = shadow.pr_info_text("/root", self.facts(body))
        prompt = shadow.judge_prompt(5, "n" * 16, diff="+ x\n", pr_info=info)
        for text in ("Title: Add the thing", "Why: it fixes x.", "- the file a.py exists", "- a test covers b",
                     "Files the task lists: a.py, tests/test_a.py", "Checks: all that ran passed"):
            self.assertIn(text, prompt)
        self.assertLess(len(prompt), 20_000)

    def test_ci_state_names_the_failed_and_pending_checks(self):
        text = shadow.ci_state_text(CHECKS + [{"name": "shard-3", "status": "COMPLETED", "conclusion": "FAILURE"},
                                              {"name": "shard-4", "status": "IN_PROGRESS"}])
        self.assertEqual(text, "Checks: failed: shard-3; pending: shard-4.")

    def test_an_oversized_body_is_cut_with_the_fixed_marker(self):
        info = shadow.pr_info_text(None, self.facts("x" * 50_000))
        self.assertIn(shadow.BODY_CUT, info)
        self.assertLessEqual(len(info), shadow.INFO_MAX)
        self.assertIn("Checks: all that ran passed", info)  # the check line is not cut away by a long body

    def test_a_pull_request_with_no_task_gets_the_title_and_the_body_only(self):
        with mock.patch("umwayi.goalstate.read_task", side_effect=AssertionError("no task to read")):
            info = shadow.pr_info_text("/root", self.facts("A plain change by a person."))
        self.assertIn("A plain change by a person.", info)
        self.assertNotIn("Checks of the task", info)
        self.assertNotIn("Files the task lists", info)


class UnclearTests(tp.Case):
    def prose(self, root, agent, prompt):
        self.asked.append(agent)
        return PROSE

    def test_the_log_line_for_an_unclear_reply_names_judge_length_and_how(self):
        roles = panel.Roles("claude-code", ("muse-code", "opencode"))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            shadow.vote(None, 7, roles, self.prose, nonce=lambda: "1" * 16, diff="+ x\n")
        text = buf.getvalue()
        self.assertIn("judge muse-code gave an unclear reply on pull request #7 (reply %d characters, read as unclear, ended: " % len(PROSE), text)
        self.assertIn("judge opencode gave an unclear reply", text)

    def test_an_unclear_vote_on_green_checks_starts_no_fix_try_and_records_waits(self):
        self.ready()
        fixes = []
        reserve = {"muse-code": "muse-b", "opencode": "opencode-b"}

        def reseated(root, builder, names, roles, silent, subject=""):
            import dataclasses
            return dataclasses.replace(roles, judges=tuple(reserve.get(j, j) if j in silent else j for j in roles.judges))

        with mock.patch.object(shadow, "_reseated", reseated):
            got = self.merge(run=self.prose, start_fix=True, run_fix=lambda *a, **k: fixes.append(a))
        self.assertEqual(got, (panelstep.REFUSED, panelstep.WAITS_UNCLEAR))
        self.assertEqual(fixes, [])
        self.assertEqual(sorted(set(self.asked)), ["muse-b", "muse-code", "opencode", "opencode-b"])  # again, then the reserve, once each

    def test_a_real_reject_code_keeps_the_fix_path(self):
        self.ready()
        self.answers = {"muse-code": "reject", "opencode": "reject"}
        self.assertEqual(self.merge(start_fix=True, run_fix=lambda *a, **k: None)[1], "fix:tests_missing")

    def test_the_unclear_judge_is_replaced_when_the_second_ask_is_clear(self):
        self.ready()
        seen = []

        def run(root, agent, prompt):
            nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
            seen.append((agent, "unclear" in prompt.lower()))
            return PROSE if agent == "opencode" and len([a for a in seen if a[0] == "opencode"]) == 1 else line(nonce)

        self.assertEqual(self.merge(run=run), ("merged", "agree"))


class FlipTests(unittest.TestCase):
    def test_a_judge_that_flips_its_code_gives_its_seat_to_the_reserve_with_a_line(self):
        roles = panel.Roles("claude-code", ("u-gpt", "u-other"))
        first = panel.Verdict("reject", ("scope",), "x")
        second = panel.Verdict("accept", ("ok",), "x")
        prior = {"u-gpt": {"unclear"}, "u-other": {"ok"}}
        said = []

        def reseated(root, builder, names, r, silent, subject=""):
            import dataclasses
            return dataclasses.replace(r, judges=tuple("u-reserve" if j in silent else j for j in r.judges))

        with mock.patch.object(shadow, "_reseated", reseated):
            new = panelstep._seat_out_flippers("/r", "b", [], roles, first, second, prior, "goal G-1 task T-01", said.append)
        self.assertEqual(new.judges, ("u-reserve", "u-other"))
        self.assertEqual(said, [panelstep.LINE_FLIPPED % ("u-gpt", "scope", "unclear", "goal G-1 task T-01", "u-reserve")])

    def test_a_judge_with_the_same_code_keeps_its_seat(self):
        roles = panel.Roles("claude-code", ("u-gpt", "u-other"))
        v = panel.Verdict("reject", ("scope",), "x")
        said = []
        new = panelstep._seat_out_flippers("/r", "b", [], roles, v, panel.Verdict("accept", ("ok",), "x"),
                                           {"u-gpt": {"scope"}}, "goal G-1", said.append)
        self.assertEqual((new, said), (roles, []))


class RevertTests(unittest.TestCase):
    """PR 595 deleted the status part that merged PR 590 added; no judge saw what main had changed."""

    def git(self, root, *args):
        import subprocess
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=root, check=True,
                              capture_output=True, text=True).stdout.strip()

    def test_a_file_that_a_merged_pr_added_after_the_base_is_named_in_the_prompt_with_its_pr_number(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            self.git(d, "init", "-q", "-b", "main")
            Path(d, "a.txt").write_text("a\n")
            self.git(d, "add", "."); self.git(d, "commit", "-qm", "base")
            head = self.git(d, "rev-parse", "HEAD")  # the stale branch of PR 595 sits at the base
            Path(d, "docs-parts").mkdir()
            Path(d, "docs-parts", "status.md").write_text("pr: 590\n")
            self.git(d, "add", "."); self.git(d, "commit", "-qm", "Merge pull request #590 from x/y")
            self.git(d, "update-ref", "refs/remotes/origin/main", "HEAD")
            got = shadow.main_changed(d, ["docs-parts/status.md", "other.py"], head)
        self.assertEqual(got, [("docs-parts/status.md", "Merge pull request #590 from x/y")])
        info = shadow.pr_info_text(None, {"title": "t", "body": "b", "main_changed": got})
        self.assertIn(shadow.MAIN_CHANGED_TITLE, info)
        self.assertIn("docs-parts/status.md (main: Merge pull request #590", info)
        prompt = shadow.judge_prompt(595, "n" * 16, diff="-pr: 590\n", pr_info=info)
        self.assertIn(shadow.REVERT_LINE, prompt)
        self.assertIn("deletes or reverts content that a merged pull request added", prompt)

    def test_an_unreadable_branch_gives_no_block(self):
        self.assertEqual(shadow.main_changed("/nonexistent-root", ["a"], "a" * 40), [])


if __name__ == "__main__":
    unittest.main()
