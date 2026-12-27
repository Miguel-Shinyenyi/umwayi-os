"""G-0716u: the seven review notes of guide row G-0410 (PR 582), each answered by a test. Real git where git is the question.
1 exact panel sets (tests/test_panel.py); 2 narrow cases kept (a kiro only rule binds kiro only; a builder that exits 0 and leaves nothing fails outcome);
3 the exit 0 commit takes named in scope paths only, and a scope failure leaves it unpushed; 4 free blocks per task in the slice end line;
5 the closed as merged line names a commit that holds the files; 6 a granted file never reaches a log, a PR body or a queue row;
7 refused judge starts are counted in the slice end line."""
from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from deploy import judgelog, judgeslice
from tests import test_g0705e_slice_end as se
from tests import test_g0415_judge_why as jw
from tests import test_g0716m_options as om
from tests import test_g0716q_judge_gaps as jg
from tests.goal import runsupport as rs
from tests.goal import test_fix_try_runner as ft
from tests.goal import test_goalrun as tg
from umwayi import giveup, goalcommit, goalfix as gf, goallog, goalpush, goalrun as gr, goalstate as gs, goal as gl, rules, taskqueue

T1 = ft.T1
runner, check = om.runner, om.check
ASK, Noted = jg.ASK, jg.Noted

KIRO = """rules:
  - id: kiro-no-chain
    title: A shell command runs one command only
    text: A shell command may not chain, pipe or redirect.
    verdict: no
    matchers:
      platform: kiro
      type: tool_execute_bash
      input_command__contains: ["&&", "|", ";"]
"""


class N2KiroRuleStaysNarrow(unittest.TestCase):
    """Note 2: the fixtures of test_g0705a and test_g0707b dropped `platform: kiro` so that the fake builder (not a kiro run) meets the rule. The
    rule itself still binds kiro only, and this proves it with the platform line kept."""

    def decide(self, platform):
        action = {"type": "tool_execute_bash", "input_command": "a | b"}
        if platform:
            action["platform"] = platform
        return rules.decide(rules.parse_rules(KIRO), action)

    def test_a_kiro_only_rule_binds_kiro_and_nothing_else(self):
        self.assertEqual((self.decide("kiro").answer, self.decide("kiro").rule_id), ("No", "kiro-no-chain"))
        for other in ("claude-code", "opencode", "codex", None):
            self.assertNotEqual(self.decide(other).rule_id, "kiro-no-chain", other)  # old code and new: the platform matcher holds
            self.assertNotEqual(self.decide(other).answer, "No", other)


class N2NothingLeftStillFailsOutcome(tg.StartCase):
    """Note 2, test 13 of test_whole_system: a builder that exits 0 and leaves NOTHING is still failed (outcome), and one that leaves only a file
    outside its scope gets no commit of umwayi either (it was `scope` in PR 582, where everything was committed)."""

    def ends(self, builder, state, reason, exit_code):
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", [builder, {"steps": rs.tester_steps()}, {"steps": rs.check_steps()}])
        self.assertEqual((out.exit, out.state, out.reason), (exit_code, state, reason), out)
        return goal

    def test_exit_0_with_nothing_left_fails_outcome(self):
        with mock.patch.object(gr._Run, "supervisor_commits", lambda self: False):
            self.ends({"steps": [{"exit": 0}], "spend": 5}, "failed", "outcome", 2)

    def test_exit_0_with_only_a_file_outside_the_scope_commits_nothing_and_fails_outcome(self):
        with mock.patch.object(gr._Run, "supervisor_commits", lambda self: False):
            goal = self.ends({"steps": [{"write": "README.md", "text": "x\n"}, {"exit": 0}], "spend": 5}, "failed", "outcome", 2)
        ahead = subprocess.run(["git", "-C", str(self.root), "rev-list", "--count", f"main..refs/heads/umwayi/{goal.lower()}-t-01"],
                               capture_output=True, text=True).stdout.strip()
        self.assertEqual(ahead, "0", "no commit on the task branch")


PLANTED = "sk-planted-AAAA1111BBBB2222CCCC3333"


class N3ExitZeroCommitIsNarrow(tg.StartCase):
    """Note 3: the supervisor commit of exit 0 work names paths. In scope files go in; a file outside the scope, a `.env` file, `.umwayi`, a
    credential shaped name and a protected file stay in the tree, and the try then ends `tree_not_clean`, not as a pull request."""

    PLANT = {".env": f"TOKEN={PLANTED}\n", ".umwayi/mark.json": "{}\n", "config/credentials.json": f'{{"k": "{PLANTED}"}}\n',
             "README.md": "outside\n", "rules.yaml": "rules: []\n"}

    def builder(self, extra):
        steps = [s for s in rs.builder_steps() if "git" not in s and "exit" not in s] + [{"write": p, "text": t} for p, t in extra.items()]
        return {"steps": steps + [{"exit": 0}], "spend": 5}

    def wt_files(self, goal):
        out = subprocess.run(["git", "-C", str(self.root), "ls-tree", "-r", "--name-only", f"refs/heads/umwayi/{goal.lower()}-t-01"],
                             capture_output=True, text=True).stdout.split()
        return set(out)

    def test_nothing_outside_the_scope_is_committed_and_nothing_is_pushed(self):
        goal = self.approved(1)
        pushed = []
        with mock.patch.object(gr._Run, "supervisor_commits", lambda self: False), \
                mock.patch.object(goalpush, "_git", lambda argv, home=False: pushed.append(argv) or (0, b"")):
            out = self.run_task(goal, "T-01", [self.builder(self.PLANT), {"steps": rs.tester_steps()}, {"steps": rs.check_steps()}])
        self.assertEqual((out.state, out.reason), ("failed", "outcome"), out)  # the leftovers keep the tree unclean: no review, no pull request
        changed = set(subprocess.run(["git", "-C", str(self.root), "diff", "--name-only", f"main..refs/heads/umwayi/{goal.lower()}-t-01"],
                                     capture_output=True, text=True).stdout.split())
        self.assertEqual(changed, {"umwayi/piece1.py", "docs-parts/status-log/G-0001-T-01.md"}, "only the in scope files are in the commit")
        self.assertFalse([a for a in pushed if "push" in a], "a failed scope reaches no push")
        tracked = subprocess.run(["git", "-C", str(self.root), "grep", "-l", PLANTED, f"refs/heads/umwayi/{goal.lower()}-t-01"],
                                 capture_output=True, text=True).stdout
        self.assertEqual(tracked, "", "the planted secret is in no commit")

    def test_exit0_commit_paths_filters_each_kind(self):
        run = NS(packet=NS(files=("umwayi/piece1.py", "config/credentials.json")), own=("docs-parts/status-log/G-0001-T-01.md",))
        entries = [("??", p) for p in ("umwayi/piece1.py", ".env", "sub/.env.local", ".umwayi/mark.json", "README.md", "rules.yaml",
                                       "docs-parts/status-log/G-0001-T-01.md", "config/credentials.json")]
        kept = gr.exit0_commit_paths(run, entries)
        self.assertEqual(kept, ["umwayi/piece1.py", "docs-parts/status-log/G-0001-T-01.md", "config/credentials.json"])  # a credential name the packet lists by name is the task's own
        run.packet.files = ("umwayi/piece1.py", "config/")
        self.assertNotIn("config/credentials.json", gr.exit0_commit_paths(run, [("??", "config/credentials.json"), ("??", "config/x.py")]) )
        self.assertIn("config/x.py", gr.exit0_commit_paths(run, [("??", "config/credentials.json"), ("??", "config/x.py")]))

    def test_the_commit_message_says_exit_0_and_names_no_push(self):
        stage, commit = goalcommit.wip_argvs("/w/t", "umwayi/g-0001-t-01", ["a.py"], True)
        self.assertIn("left uncommitted after an exit 0 run", " ".join(commit))
        self.assertNotIn("push", stage + commit)


class N4FreeBlocksInTheSliceEnd(ft.FixCase):
    def log_free_blocks(self, goal, task, n):
        w = goallog.Writer(gs.events_path(self.root, goal, task), __import__('time').time).open()
        for i in range(n):
            w.append(goallog.BLOCK_FREE_KIND, {"try_n": 1, "blocked": {"rule": "oc-ask-agent", "answer": "Ask me first", "type": "tool_agent"}})

    def test_the_count_per_task_and_the_line(self):
        goal = self.approved(n=1)
        self.assertEqual(gf.free_blocks_line(self.root), "")  # no free block: no line
        self.log_free_blocks(goal, T1, 3)
        self.assertEqual(gf.free_block_counts(self.root), {f"{goal} {T1}": 3})
        self.assertEqual(gf.free_blocks_line(self.root),
                         f"Free blocks (Ask me first or No rule blocks that were no failed try, per task, most first): {goal} {T1} 3.")


class N4DriverLine(se.SliceEndTests):
    def test_the_slice_end_names_the_free_blocks_and_the_refused_judge_starts(self):
        d = self.make()
        with mock.patch.object(gf, "free_blocks_line", return_value="Free blocks (x): G-M0154 T-02 4."), \
                mock.patch.object(judgeslice, "tallies", return_value={"runs": 0, "rule_refused": 3}):
            lines = d.slice_end_lines()
        self.assertIn("Free blocks (x): G-M0154 T-02 4.", lines)
        self.assertIn("Refused judge starts: 3 (a rule refused the start of a judge run; no owner row is filed).", lines)

    def test_zero_prints_neither_line(self):
        d = self.make()
        with mock.patch.object(gf, "free_blocks_line", return_value=""), mock.patch.object(judgeslice, "tallies", return_value={"runs": 0}):
            lines = d.slice_end_lines()
        self.assertFalse([x for x in lines if x.startswith(("Free blocks", "Refused judge starts"))])


class N7RefusedJudgeStartIsCounted(jg.RuleGap):
    def test_a_refused_start_adds_one_to_the_slice_tally_and_files_no_owner_row(self):
        self.assertFalse((Path(self.root) / "queue.md").exists())
        self.assertEqual(judgeslice.tallies(self.root).get("rule_refused", 0), 0)
        self.log(Noted(ASK, 3)).run(self.root, "u-bedrock-read-gptoss20b", jw.prompt())
        self.assertEqual(judgeslice.tallies(self.root).get("rule_refused"), 1)  # old code: no such count
        self.assertFalse((Path(self.root) / "queue.md").exists(), "no queue row of any kind was filed")


class N5ClosedAsMergedNamesTheCommit(ft.FixCase):
    def test_the_commit_of_the_line_is_the_tip_of_main_and_holds_every_listed_file(self):
        goal = self.approved(n=1)
        files = ["README.md"]
        sha = gl._files_on_main(self.root, files)
        tip = rs.git(self.root, "rev-parse", "main").strip()
        self.assertEqual(sha, tip)
        for f in files:
            self.assertEqual(subprocess.run(["git", "-C", str(self.root), "cat-file", "-e", f"{sha}:{f}"]).returncode, 0, f)
        self.assertIsNone(gl._files_on_main(self.root, ["README.md", "no/such/file.py"]), "one file missing: no close")

    def test_the_line_and_the_record_carry_that_commit(self):
        goal = self.approved(n=1)
        gs.change_state(self.root, goal, T1, "running", "start", when="2026-12-27", now=1)
        gs.change_state(self.root, goal, T1, "failed", "empty", when="2026-12-27", now=2, facts=[("cause", {"word": "already_done"})])
        said = []
        tip = rs.git(self.root, "rev-parse", "main").strip()
        files = list(gs.read_task(self.root, goal, T1)["packet"]["files"])
        with mock.patch.object(gl, "_files_on_main", return_value=tip), mock.patch.object(gr, "cleanup_merged", return_value="none"):
            self.assertTrue(gl.close_satisfied(gl.make_ctx(self.root, out=said.append), goal, T1))
        self.assertEqual(gs.read_task(self.root, goal, T1)["commit"], tip)
        self.assertIn(f"every file it lists is in commit {tip[:12]}), so it is closed as merged (observed)", said[0])
        self.assertTrue(files)


class N6GrantNeverReachesALogAPRBodyOrARow(om.Scratch):
    """Note 6: a granted file has a plain name and its text goes into ONE re-ask prompt (scrubbed with the scribe line filter). A secret NAMED file is
    never read. The planted content must be in no file the run wrote (logs, the why file, queue rows, the NEED record) and in no say line."""

    def tree_text(self):
        out = []
        for base, _dirs, names in os.walk(self.root):
            for n in names:
                p = Path(base, n)
                if p.name in ("x", ".env", "notes.txt", "api_key.txt"):
                    continue  # the planted sources themselves
                try:
                    out.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
        return "\n".join(out)

    def test_a_secret_named_file_is_never_read_and_its_content_reaches_nothing(self):
        (self.root / ".env").write_text(f"TOKEN={PLANTED}\n", encoding="utf-8")
        (self.root / "config").mkdir()
        (self.root / "config" / "api_key.txt").write_text(f"{PLANTED}\n", encoding="utf-8")
        for target in (".env", "config/api_key.txt"):
            fake, said, asked = runner(self.root, [])
            check(fake, f"NEED: read {target}")
            self.assertEqual(asked, [], target)
            self.assertNotIn(PLANTED, "\n".join(str(x) for x in said))
        self.assertNotIn(PLANTED, self.tree_text())
        self.assertNotIn(PLANTED, "\n".join(f"{r.title} {r.recommendation}" for r in taskqueue.list_rows(self.root)))

    def test_a_plain_named_file_with_a_planted_secret_line_is_scrubbed_before_the_one_prompt(self):
        (self.root / "notes.txt").write_text(f"the plain line\nAPI_TOKEN={PLANTED}\npassword = hunter2\nAuthorization: Bearer {PLANTED}\n", encoding="utf-8")
        fake, said, asked = runner(self.root, [["done"]])
        check(fake, "NEED: read notes.txt")
        self.assertEqual(len(asked), 1)
        self.assertIn("the plain line", asked[0])
        for secret in (PLANTED, "hunter2"):
            self.assertNotIn(secret, asked[0])
        self.assertNotIn(PLANTED, "\n".join(str(x) for x in said))
        self.assertNotIn(PLANTED, self.tree_text())
        self.assertNotIn("the plain line", self.tree_text(), "the granted text is kept nowhere (the NEED record holds names and outcomes only)")

    def test_the_patterns_are_listed_in_the_research_doc(self):
        doc = (Path(__file__).resolve().parent.parent / "docs" / "research-g0716u.md").read_text(encoding="utf-8")
        for word in ("secret", "token", "api[_-]?key", "password", "passwd", "credential", "private", ".pem", ".key", "id_rsa", "id_ed25519",
                     "git-crypt", ".p12", ".pfx", ".netrc", ".npmrc", ".pypirc", "keychain", ".ssh", ".aws", ".env"):
            self.assertIn(word, doc, word)
        self.assertTrue(giveup.is_secret("a/.env") and giveup.is_secret("deploy/server.pem") and not giveup.is_secret("umwayi/goalrun.py"))


for _cls in (N2NothingLeftStillFailsOutcome, N3ExitZeroCommitIsNarrow, N4FreeBlocksInTheSliceEnd, N4DriverLine, N7RefusedJudgeStartIsCounted,
             N5ClosedAsMergedNamesTheCommit, N6GrantNeverReachesALogAPRBodyOrARow):  # the inherited tests are not run again here
    for _name in dir(_cls):
        if _name.startswith("test_") and _name not in _cls.__dict__:
            setattr(_cls, _name, None)


if __name__ == "__main__":
    unittest.main()
