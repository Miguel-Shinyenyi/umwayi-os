"""N29 (E56-12, Q-1926): a draft pull request that the last loop pass opened is marked ready by an end step, so that CI starts.

e2e56 opened #608 in its last pass; every loop was asked to end; `goalloop._mark_ready` ran in no pass; the draft stayed a draft with every
job skipped. GitHub is faked at `goalpr._gh`, as in test_loop_ready_draft. The records, the rules and the logbook are real.
"""

import types
import unittest
from unittest import mock

from deploy import driver as dr
from tests import test_loop_ready_draft as base
from umwayi import goalloop, goalpr, kill

READY, PR, T1 = base.READY, base.PR, base.T1


class EndCase(base.Case):
    def setUp(self):
        self.tick, self.sleeps = 0.0, []
        super().setUp()

    def end_sleep(self, s):
        self.sleeps.append(s)
        self.tick += s

    def end(self, **kw):
        return goalloop.ready_at_end(self.ctx(), sleep=self.end_sleep, mono=lambda: self.tick, **kw)

    def ready_lines(self):
        return [line for line in (self.out + self.err) if line.startswith("Ready at slice end")]


class NoLoopPassTests(EndCase):
    def test_the_bug_no_pass_means_no_ready(self):
        """The old state: the loops ended, so nothing asked `gh pr ready`."""
        self.assertEqual(self.github.ready, [])
        self.assertTrue(goalpr.is_draft(base.REPO, PR, self.branch))

    def test_the_end_step_marks_the_draft_ready_once_with_one_line(self):
        self.assertEqual(self.end(), 1, self.said())
        self.assertEqual(self.github.ready, [READY])
        self.assertEqual(len(self.ready_lines()), 1, self.said())
        self.assertIn(f"pull request #{PR} was marked ready", self.ready_lines()[0])
        self.assertEqual(self.end(), 0)  # a second end step (a restart of the loop) marks nothing again
        self.assertEqual(self.github.ready, [READY])
        self.assertEqual(len(self.ready_lines()), 1)

    def test_it_waits_for_the_skipped_draft_runs_to_finish_first(self):
        self.github.view["statusCheckRollup"] = [base.run("COMPLETED", "SKIPPED"), base.run("IN_PROGRESS")]
        reads = []

        def later():
            reads.append(1)
            if len(reads) >= 4:
                self.github.view["statusCheckRollup"] = [base.run("COMPLETED", "SKIPPED")]

        self.github.on_view = later
        self.assertEqual(self.end(), 1, self.said())
        self.assertTrue(self.sleeps, "no wait happened")
        self.assertEqual(self.github.ready, [READY])
        self.assertIn("skipped draft runs", self.ready_lines()[0])

    def test_it_gives_up_after_the_wait_and_says_so(self):
        self.github.view["statusCheckRollup"] = [base.run("QUEUED")]
        self.assertEqual(self.end(wait_s=30, look_s=10), 0)
        self.assertEqual(self.github.ready, [])
        self.assertIn("still a draft after", self.ready_lines()[0])

    def test_a_pull_request_that_is_not_a_draft_is_left_alone_without_waiting(self):
        self.github.view["isDraft"] = False
        self.assertEqual(self.end(), 0)
        self.assertEqual((self.github.ready, self.sleeps, self.ready_lines()), ([], [], []))

    def test_only_the_runs_own_task_pull_request(self):
        with mock.patch.object(goalpr, "own_number", lambda *a: None):
            self.assertEqual(self.end(), 0)
        self.github.open = [12]  # not open any more under its number
        self.assertEqual(self.end(), 0)
        self.assertEqual(self.github.ready, [])

    def test_no_ready_without_the_yes_rule_and_no_ready_with_the_kill_switch(self):
        path = self.root / "rules.yaml"
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace(base.PUBLISH_YES, ""), encoding="utf-8")
        self.assertEqual(self.end(), 0)
        self.assertIn("goal_publish rule did not say Yes", "\n".join(self.ready_lines()))
        path.write_text(text, encoding="utf-8")
        kill.turn_on(self.root, self.when)
        self.assertEqual(self.end(), 0)
        self.assertEqual(self.github.ready, [])


class DriverTests(unittest.TestCase):
    def test_the_driver_end_step_calls_the_goal_function_and_never_raises(self):
        seen = []
        stub = types.SimpleNamespace(stop_asked=lambda: False, deadline_left=lambda: 100)
        self.assertEqual(dr.Driver.ready_at_slice_end(stub, ready=lambda wait: seen.append(wait) or 1), 1)
        self.assertEqual(seen, [100 - dr.CI_WAIT_MARGIN_S if 100 > dr.CI_WAIT_MARGIN_S else 0])
        stub.stop_asked = lambda: True
        self.assertEqual(dr.Driver.ready_at_slice_end(stub, ready=lambda wait: 1 / 0), 0)
        stub.stop_asked = lambda: False
        self.assertEqual(dr.Driver.ready_at_slice_end(stub, ready=lambda wait: 1 / 0), 0)

    def test_the_panel_says_draft_not_that_the_checks_run(self):
        out = []
        draft = {"on": True}
        stub = types.SimpleNamespace(p=types.SimpleNamespace(id="proj"), out=out.append, root="/x",
                                     wait_for_checks=lambda number, running=None: True, _passed_over={})
        stub.pr_batch = lambda: types.SimpleNamespace(is_draft=lambda root, n: draft["on"], ci_running=lambda root, n: True)
        for name in ("pr_draft", "draft_line"):
            setattr(stub, name, types.MethodType(getattr(dr.Driver, name), stub))
        with mock.patch("deploy.panelstep._gh_head", lambda root, n: "h"), \
                mock.patch("umwayi.panelbackup.shadow_on", lambda root: False):
            self.assertTrue(dr.Driver.checks_still_run(stub, 608))
            draft["on"] = False
            self.assertTrue(dr.Driver.checks_still_run(stub, 608))
        self.assertIn("pull request #608 is a draft, its checks are skipped until it is marked ready", out[0])
        self.assertNotIn("still run", out[0])
        self.assertIn("the checks of pull request #608 still run", out[1])


if __name__ == "__main__":
    unittest.main()
