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

    def test_a_builder_that_is_not_confined_still_fails_with_no_commit(self):
        with mock.patch.object(gr._Run, "supervisor_commits", lambda self: False):
            self.ends(self.uncommitted(), "failed", "outcome", 2)

    def test_a_file_outside_the_packet_is_still_refused_after_the_supervisor_commit(self):
        steps = [s for s in rs.builder_steps(files={"umwayi/piece1.py": "x\n", "umwayi/other.py": "y\n"}) if "git" not in s]
        with mock.patch.object(gr._Run, "supervisor_commits", lambda self: True):
            self.ends({"steps": steps, "spend": 5}, "failed", "scope", 2)


if __name__ == "__main__":
    unittest.main()


class WhoCommitsTests(unittest.TestCase):
    def decide(self, confine, enforced, found=True):
        run = gr._Run.__new__(gr._Run)
        run.root, run.g = "/r", {"builder": "b"}
        run.env = mock.Mock(when=lambda: "2026-12-08")
        agent = mock.Mock(confine=confine)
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
