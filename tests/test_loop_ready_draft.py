"""G-0131: a goal loop pass marks its own open draft pull request ready once, so that CI starts, and never merges.

GitHub is faked at `goalpr._gh`, the one place gh is started, so nothing reaches the network. The goal records, the rules,
the logbook and the loop are real. A task is run to review with fake helpers and recorded as published, as goalpr does.
"""

import json
import shutil
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from umwayi import goalloop, goalpr, goalpush, kill, logbook

T1 = "T-01"
REPO = "owner/project"
PR = 7
PUBLISH_YES = """  - id: publish-yes
    title: goal branches may be published
    text: Allowed.
    verdict: yes
    matchers:
      type: goal_publish
"""
READY = ["pr", "ready", str(PR), "--repo", REPO]


def run(status, conclusion=""):
    return {"__typename": "CheckRun", "status": status, "conclusion": conclusion}


class FakeGitHub:
    """Answers the reads of the loop. `pr ready` is kept in `ready`; any other call that writes fails the test."""

    def __init__(self, branch):
        self.open = [PR]
        self.view = {"state": "OPEN", "isDraft": True, "headRefName": branch,
                     "statusCheckRollup": [run("COMPLETED", "SKIPPED")]}
        self.broken = set()
        self.ready = []
        self.ready_code = 0
        self.on_view = None

    def __call__(self, argv):
        words = argv[1:]
        if words[:2] == ["pr", "ready"]:
            self.ready.append(words)
            return self.ready_code, b""
        if words[:2] == ["pr", "list"]:
            if "list" in self.broken:
                return 1, b""
            return 0, json.dumps([{"number": n} for n in self.open]).encode()
        if words[:2] == ["pr", "view"]:
            if "isDraft" not in words[-1]:
                return 1, b""  # the reads of the other loop steps
            if self.on_view:
                self.on_view()
            if "view" in self.broken:
                return 1, b""
            return 0, self.view if isinstance(self.view, bytes) else json.dumps(self.view).encode()
        if words[:2] in (["run", "list"], ["run", "view"]):
            return 1, b""
        raise AssertionError(f"an unexpected gh call: {words}")


class Case(cs.CmdCase):
    def setUp(self):
        super().setUp()
        with open(self.root / "rules.yaml", "a", encoding="utf-8") as f:
            f.write(PUBLISH_YES)
        self.goal = self.approved(n=1)
        self.assertEqual(self.run_task(self.goal, T1, self.good_scripts()).state, "in review", self.out)
        self.branch = f"umwayi/{self.goal.lower()}-t-01"
        logbook.append(self.root, logbook.Entry(
            self.when, goalpr.SOURCE, f"Goal {self.goal} task {T1}: draft pull request attempt ended",
            f"Pull requests asked for: 1. Opened as a draft: 1, number {PR}.", "Nothing was merged."))
        self.github = FakeGitHub(self.branch)
        real_which = shutil.which
        for p in (mock.patch.object(goalpr, "_gh", self.github),
                  mock.patch.object(shutil, "which", lambda n, *a, **k: "/fake/gh" if n == "gh" else real_which(n, *a, **k)),
                  mock.patch.object(goalpush, "origin_repo", lambda root: REPO),
                  mock.patch.object(goalpr, "_origin_on_github", lambda root, repo: True)):
            p.start()
            self.addCleanup(p.stop)
        del self.out[:], self.err[:]

    def loop(self, passes=1):
        return goalloop.run_loop(self.ctx(), self.goal, 1, passes, lambda s: None)

    def said(self):
        return "\n".join(self.out + self.err)


class MarksReadyTests(Case):
    def test_a_draft_with_skipped_and_finished_checks_is_marked_ready(self):
        self.github.view["statusCheckRollup"] = [run("COMPLETED", "SKIPPED"), run("COMPLETED", "FAILURE"),
                                                 {"__typename": "StatusContext", "state": "SUCCESS"}]
        self.assertEqual(self.loop(), 0, self.err)
        self.assertEqual(self.github.ready, [READY], self.said())
        self.assertEqual(goalpr.ready_argv("/fake/gh", REPO, PR), ["/fake/gh", *READY])

    def test_a_draft_with_no_check_is_marked_ready(self):
        self.github.view["statusCheckRollup"] = []
        self.loop()
        self.assertEqual(self.github.ready, [READY], self.said())


class NotReadyTests(Case):
    def assert_not_ready(self):
        self.loop(passes=2)
        self.assertEqual(self.github.ready, [], self.said())

    def test_no_ready_while_a_check_is_queued_or_running(self):
        for check in (run("QUEUED"), run("IN_PROGRESS"), run("WAITING"), run("PENDING"), run("REQUESTED"),
                      {"__typename": "StatusContext", "state": "PENDING"},
                      {"__typename": "StatusContext", "state": "EXPECTED"}):
            with self.subTest(check=check):
                self.github.view["statusCheckRollup"] = [run("COMPLETED", "SKIPPED"), check]
                self.assert_not_ready()

    def test_no_ready_when_the_answer_is_unreadable_or_it_is_not_an_own_open_draft(self):
        good = dict(self.github.view)
        views = [b"not json", b"[]", {}, dict(good, isDraft=False), dict(good, state="CLOSED"), dict(good, state="MERGED"),
                 dict(good, headRefName="someone/else"), dict(good, statusCheckRollup=None),
                 dict(good, statusCheckRollup=["odd"]), dict(good, statusCheckRollup=[{"status": "COMPLETED"}])]
        for view in views:
            with self.subTest(view=view):
                self.github.view = view
                self.assert_not_ready()
        self.github.view = good
        for broken in ("view", "list"):
            with self.subTest(broken=broken):
                self.github.broken = {broken}
                self.assert_not_ready()

    def test_no_ready_for_a_pull_request_that_is_not_in_the_open_list(self):
        self.github.open = [12]
        self.assert_not_ready()

    def test_no_ready_for_a_pull_request_umwayi_did_not_open(self):
        with mock.patch.object(goalpr, "own_number", lambda *a: None):
            self.assert_not_ready()

    def test_no_ready_without_a_yes_rule(self):
        path = self.root / "rules.yaml"
        text = path.read_text(encoding="utf-8")
        for changed in (text.replace(PUBLISH_YES, ""), text.replace(PUBLISH_YES, PUBLISH_YES.replace("yes\n    m", "no\n    m")),
                        text.replace(PUBLISH_YES, PUBLISH_YES + "      repo: other/repo\n")):
            with self.subTest(changed=changed[-80:]):
                path.write_text(changed, encoding="utf-8")
                self.assert_not_ready()
        self.assertIn("goal_publish rule did not say Yes", self.said())
        path.write_text(text, encoding="utf-8")
        self.loop()  # a refusal is not recorded as a try: a restarted loop asks again
        self.assertEqual(self.github.ready, [READY], self.said())

    def test_no_ready_while_the_kill_switch_is_on(self):
        kill.turn_on(self.root, self.when)
        self.assertEqual(self.loop(passes=2), 3)
        self.assertEqual(self.github.ready, [])

    def test_no_ready_when_the_kill_switch_comes_on_during_the_pass(self):
        self.github.on_view = lambda: kill.turn_on(self.root, self.when)
        self.loop()
        self.assertEqual(self.github.ready, [], self.said())


class OnceTests(Case):
    def test_later_passes_and_a_restarted_loop_do_not_mark_it_again(self):
        self.loop(passes=3)
        self.loop(passes=2)  # GitHub still shows a draft, as after the owner set it back
        self.assertEqual(self.github.ready, [READY], self.said())

    def test_a_ready_that_failed_is_not_tried_again(self):
        self.github.ready_code = 1
        self.loop(passes=3)
        self.loop(passes=2)
        self.assertEqual(self.github.ready, [READY])
        self.assertIn("It is not tried again", self.said())


if __name__ == "__main__":
    unittest.main()
