"""Q-r4 (owner, 2026-12-08, option A): under enforced mode a confined builder can only read the root's .git, so the supervisor commits
its work (umwayi/goalcommit.py) before the scope check. A builder that is not confined keeps today's rule: no commit is failed."""
import subprocess
import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_goalrun import StartCase
from umwayi import goalcommit, goalrun as gr

BRANCH = "umwayi/g-0001-t-01"


class ArgvTests(unittest.TestCase):
    def test_the_two_lists_are_fixed(self):
        stage, commit = goalcommit.argvs("/w/t", BRANCH)
        head = ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "commit.gpgSign=false",
                "-c", "user.name=umwayi-os supervisor", "-c", "user.email=umwayi-os@invalid", "-C", "/w/t"]
        self.assertEqual(stage, head + ["add", "--all", "--", "."])
        self.assertEqual(commit, head + ["commit", "--no-verify", "--quiet", "--message",
                                         f"umwayi-os supervisor: the builder's work on {BRANCH}, committed under enforced mode"])

    def test_no_push_no_force_no_amend(self):
        for argv in goalcommit.argvs("/w/t", BRANCH):
            for word in ("push", "--force", "-f", "--amend", "reset", "merge"):
                self.assertNotIn(word, argv)

    def test_bad_shapes_are_refused(self):
        for d, b in (("w/t", BRANCH), ("/w/t\n", BRANCH), ("/w/t", "main"), ("/w/t", "umwayi/g-0001-t-01;x"), ("/w/t", None)):
            with self.assertRaises(ValueError, msg=(d, b)):
                goalcommit.argvs(d, b)


class SupervisorCommitTests(StartCase):
    def ends(self, builder, state, reason, exit_code):
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", [builder, {"steps": rs.tester_steps()}, {"steps": rs.check_steps()}])
        self.assertEqual((out.exit, out.state, out.reason), (exit_code, state, reason), out)
        return goal

    def uncommitted(self):
        steps = [s for s in rs.builder_steps() if "git" not in s]  # writes the packet's file and the status part, no git
        return {"steps": steps, "spend": 5}

    def test_a_confined_builder_s_work_is_committed_by_the_supervisor_and_goes_on(self):
        with mock.patch.object(gr._Run, "supervisor_commits", lambda self: True):
            goal = self.ends(self.uncommitted(), "in review", "checked", 0)
        log = subprocess.run(["git", "-C", str(self.root), "log", "-1", "--format=%an|%s", f"refs/heads/umwayi/{goal.lower()}-t-01"],
                             capture_output=True, text=True).stdout.strip()
        self.assertTrue(log.startswith("umwayi-os supervisor|umwayi-os supervisor: the builder's work on"), log)

    def test_a_builder_that_is_not_confined_and_leaves_changes_is_committed_for_after_an_exit_0(self):
        # G-0716p (E42-55): the old test said such a builder fails with no_commit. Now the changes of an exit 0 are committed by umwayi and judged by the
        # scope check, the checks and the tester (nothing is passed unchecked).
        with mock.patch.object(gr._Run, "supervisor_commits", lambda self: False):
            self.ends(self.uncommitted(), "in review", "checked", 0)

    def test_a_builder_that_is_not_confined_and_leaves_nothing_still_fails_with_no_commit(self):
        with mock.patch.object(gr._Run, "supervisor_commits", lambda self: False):
            self.ends({"steps": [{"exit": 0}], "spend": 5}, "failed", "outcome", 2)

    def test_a_file_outside_the_packet_is_still_refused_after_the_supervisor_commit(self):
        steps = [s for s in rs.builder_steps(files={"umwayi/piece1.py": "x\n", "umwayi/other.py": "y\n"}) if "git" not in s]
        with mock.patch.object(gr._Run, "supervisor_commits", lambda self: True):
            # G-0717y (E44-07): the stray file is left out of the commit, so it is never in a commit; the try ends `tree_not_clean`
            # (a free restart, not a counted scope failure) and the out of task line names the path
            self.ends({"steps": steps, "spend": 5}, "failed", "outcome", 2)


class WhoCommitsTests(unittest.TestCase):
    def decide(self, confine, enforced, found=True, platform="claude-code", writes=False):
        run = gr._Run.__new__(gr._Run)
        run.root, run.g = "/r", {"builder": "b"}
        run.env = mock.Mock(when=lambda: "2026-12-08")
        agent = mock.Mock(confine=confine, platform=platform, writes=writes)
        agent.name = "b"
        find = (lambda agents_, name: agent) if found else mock.Mock(side_effect=gr.UsageError("no such agent"))
        with mock.patch.object(gr.agents, "load", lambda root: []), mock.patch.object(gr.agents, "find", find), \
                mock.patch.object(gr.agents, "scrub_applies", lambda root, name, today: enforced):
            return gr._Run.supervisor_commits(run)

    def test_only_a_confined_builder_under_enforced_mode(self):
        self.assertTrue(self.decide(True, True))
        self.assertFalse(self.decide(True, False))
        self.assertFalse(self.decide(False, True))
        self.assertFalse(self.decide("yes", True))  # only the value True
        self.assertFalse(self.decide(True, True, found=False))


    def test_a_codex_builder_is_always_committed_for(self):
        """G-0517: Codex in `workspace-write` cannot write the git folder of a task worktree (Mac run, 2026-12-23)."""
        self.assertTrue(self.decide(False, False, platform="codex", writes=True))
        self.assertFalse(self.decide(False, False, platform="codex", writes=False))
        self.assertFalse(self.decide(False, False, platform="opencode", writes=True))


class FastNoCommitTests(StartCase):
    """G-0517: a builder that ends with no commit in under a minute gets one fixed line, and one that changed nothing is drawn no more."""

    def test_a_builder_that_does_nothing_gets_the_line_and_is_marked_out(self):
        goal = self.approved(1)
        with mock.patch.object(gr._Run, "supervisor_commits", lambda self: False):
            seen = []
            with mock.patch.object(gr._Run, "say", lambda self, text: seen.append(text)):
                out = self.run_task(goal, "T-01", [{"steps": [{"exit": 0}], "spend": 5}])
        self.assertEqual((out.exit, out.state), (2, "failed"), out)
        lines = [t for t in seen if "and no commit (exit class " in t]
        self.assertEqual(len(lines), 1, seen)
        self.assertRegex(lines[0], r"Builder \S+ ended after \d+ s with exit code 0 and no commit \(exit class \w+, usage limit words no\)\.")
        from umwayi import roleseats
        self.assertTrue(roleseats.out_today_names(self.root))

    def test_a_builder_that_left_changes_is_not_marked_out(self):
        goal = self.approved(1)
        steps = [s for s in rs.builder_steps() if "git" not in s]
        with mock.patch.object(gr._Run, "supervisor_commits", lambda self: False):
            # G-0716p (E42-55): the changes are committed for by umwayi and go on to the tester and the check (the old run ended failed, no commit)
            out = self.run_task(goal, "T-01", [{"steps": steps, "spend": 5}, {"steps": rs.tester_steps()}, {"steps": rs.check_steps()}])
        self.assertEqual((out.exit, out.state), (0, "in review"), out)
        from umwayi import roleseats
        self.assertFalse(roleseats.out_today_names(self.root))


class BuilderCardTests(unittest.TestCase):
    """Enforced run 3 (2026-12-08): the confined builder tried a chained git commit, a rule refused it, and the task stopped. A builder
    whose work the supervisor commits is told so, and is not told to commit."""

    def prompt(self, supervisor_commits):
        packet = gr.gp.Packet("T-01", "Do the numbered piece of work now.", (), ("Check one can be answered.",), {}, 30, "sonnet",
                              "low", ("notes/scratch.md",), 10)
        return gr.builder_prompt(packet, "G-0001", "T-01", BRANCH, "2026-12-08", "0123456789abcdef",
                                 supervisor_commits=supervisor_commits)

    def test_a_confined_builder_is_told_umwayi_commits_and_not_to_run_git_add_or_commit(self):
        text = self.prompt(True)
        self.assertIn(gr.SUPERVISOR_COMMITS_LINE, text)
        self.assertIn("Do not run git add or git commit", text)
        self.assertNotIn("Commit your work on this branch", text)
        self.assertIn("Do not push", text)

    def test_any_other_builder_still_commits_its_own_work(self):
        text = self.prompt(False)
        self.assertIn("Commit your work on this branch", text)
        self.assertNotIn(gr.SUPERVISOR_COMMITS_LINE, text)


class FastNoCommitLastLineTests(StartCase):
    """G-0586: an exit 0 with no commit shows the last line the helper printed, as redacted plain words."""

    def line_for(self, printed):
        goal = self.approved(1)
        with mock.patch.object(gr._Run, "supervisor_commits", lambda self: False):
            seen = []
            with mock.patch.object(gr._Run, "say", lambda self, text: seen.append(text)):
                self.run_task(goal, "T-01", [{"steps": [{"print": printed}, {"exit": 0}], "spend": 5}])
        lines = [t for t in seen if "and no commit (exit class " in t]
        self.assertEqual(len(lines), 1, seen)
        return lines[0]

    def test_the_last_line_is_added(self):
        # G-0716m: the old text said `I could not find ...`; a report that says cannot with no Tried and Need lines gets ONE more prompt, and its answer
        # became the last line. The text now has no cannot word, so this proves the last line of the one run.
        line = self.line_for("I looked for the file named in the task")
        self.assertIn("; last line: I looked for the file named in the task.", line)

    def test_a_secret_and_an_email_are_redacted(self):
        line = self.line_for("sk-" + "a1b2c3d4e5f6g7h8i9j0k1l2m3n4 mail me at someone@example.com")
        self.assertNotIn("a1b2c3d4e5f6g7h8i9j0", line)
        self.assertNotIn("someone@example.com", line)

    def test_it_is_cut_at_200_characters(self):
        line = self.line_for(" ".join(["word"] * 100))
        said = line.split("last line: ", 1)[1]
        self.assertLessEqual(len(said), 201)


if __name__ == "__main__":
    unittest.main()
