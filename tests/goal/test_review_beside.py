"""The owner, 2026-12-13: the guide's check runs beside the tester and no longer waits for it. What must stay true:
the task is in review only when the tester passed and the guide accepted; a tester result that ends the task comes
first and the check's answer is then not used; the record moves once; the check does not see the tester's verdicts."""
import json
import time
import unittest
from unittest import mock

from umwayi import goalpacket as gp
from umwayi import goalrun as gr
from umwayi import goalstate as gs

from tests.goal import runsupport as rs

LINE = "the guide's check runs beside the tester"


class BesideCase(rs.RunCase):
    def beside(self, goal, scripts, **kw):
        return self.run_task(goal, "T-01", scripts, review_beside=True, **kw)

    def events(self, goal):
        path = gs.events_path(self.root, goal, "T-01")
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def kinds(self, goal, *wanted):
        return [e.get("kind") for e in self.events(goal) if e.get("kind") in wanted]

    def scripts(self, tester=("pass",), check="accept", tester_extra=(), check_extra=()):
        return [{"steps": rs.builder_steps(), "spend": 10},
                {"steps": list(tester_extra) + rs.tester_steps(tester), "spend": 4},
                {"steps": list(check_extra) + rs.check_steps(check), "spend": 3}]


class BesideTests(BesideCase):
    def test_both_pass_and_the_task_is_in_review_with_the_events_in_the_old_order(self):
        goal = self.approved(1)
        out = self.beside(goal, self.scripts())
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        self.assertEqual(self.children.started(), 4)  # the builder, the tester, the check beside it, the final look
        self.assertTrue(any(LINE in line for line in self.out))
        self.assertTrue(any("reads the tester's evidence for its final answer" in line for line in self.out))
        self.assertEqual(self.kinds(goal, "check_result", "guide_check"), ["check_result", "guide_check"])  # one answer
        roles = [e["data"]["role"] for e in self.events(goal) if e.get("kind") == "started"]
        self.assertEqual(roles, ["builder", "tester", "check", "check"])

    def test_the_two_helpers_really_run_at_the_same_time(self):
        goal = self.approved(1)
        wait = [{"sleep": 1.5}]
        self.make_env(self.scripts(tester_extra=wait, check_extra=wait), review_beside=True)
        self.children.final_scripts = [{"steps": rs.check_steps(), "spend": 1}]  # the final look does not sleep
        run = gr._Run(self.env, goal, "T-01")
        seen = {}
        real = run.tester_run

        def timed():
            t0 = time.monotonic()
            try:
                real()
            finally:
                seen["tester"] = time.monotonic() - t0
        run.tester_run = timed
        t0 = time.monotonic()
        out = run.go_pipeline()
        took = time.monotonic() - t0
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        # The check started while the tester still ran: its start is on the record before the tester's first verdict.
        # (It was a clock comparison, which failed on a busy machine: the builder and the final look are in `took`.)
        events = [(e.get("kind"), (e.get("data") or {}).get("role")) for e in self.events(goal)]
        self.assertLess(events.index(("started", "check")), events.index(("check_result", None)), events)
        self.assertGreater(seen["tester"], 1.4, (took, seen))

    def test_a_tester_fail_ends_the_task_as_before_and_the_guides_answer_is_not_used(self):
        goal = self.approved(1)
        out = self.beside(goal, self.scripts(tester=("fail",), check="accept"))
        self.assertEqual((out.exit, self.task_state(goal)), (2, ("failed", "tests")), self.out)
        self.assertEqual(self.kinds(goal, "check_result", "guide_check"), ["check_result"])

    def test_a_tester_fail_stops_a_check_that_is_still_running(self):
        goal = self.approved(1)
        t0 = time.monotonic()
        out = self.beside(goal, self.scripts(tester=("fail",), check_extra=[{"sleep": 30.0}]))
        self.assertEqual(self.task_state(goal), ("failed", "tests"), self.out)
        self.assertLess(time.monotonic() - t0, 20)
        self.assertEqual(out.word, "check_failed")
        for p in self.children.procs:
            self.assertIsNotNone(p.poll())

    def test_a_guide_reject_with_a_tester_pass_fails_the_task_as_before(self):
        goal = self.approved(1)
        out = self.beside(goal, self.scripts(check="reject"))
        self.assertEqual((out.exit, out.word), (2, "guide_rejected"), self.out)
        self.assertEqual(self.task_state(goal)[0], "failed")
        self.assertEqual(self.kinds(goal, "check_result", "guide_check"), ["check_result", "guide_check"])

    def test_a_guide_reject_that_comes_first_waits_for_the_tester_and_the_tester_fail_wins(self):
        goal = self.approved(1)
        out = self.beside(goal, self.scripts(tester=("fail",), check="reject", tester_extra=[{"sleep": 1.0}]))
        self.assertEqual(out.word, "check_failed", self.out)
        self.assertEqual(self.kinds(goal, "check_result", "guide_check"), ["check_result"])

    def test_a_check_answer_that_cannot_be_read_needs_the_owner_only_after_the_tester_passed(self):
        goal = self.approved(1)
        scripts = self.scripts()
        scripts[2] = {"steps": [{"print": "no answer"}], "spend": 3}
        out = self.beside(goal, scripts)
        self.assertEqual(out.word, "result_unparsed", self.out)
        self.assertEqual(self.kinds(goal, "check_result", "guide_check"), ["check_result"])

    def test_an_accept_that_turns_into_a_reject_at_the_final_look_fails_the_task(self):
        goal = self.approved(1)
        self.make_env(self.scripts(), review_beside=True)
        self.children.final_scripts = [{"steps": rs.check_steps("reject"), "spend": 2}]
        out = gr.run_task(self.env, goal, "T-01")
        self.assertEqual((out.exit, out.word), (2, "guide_rejected"), self.out)
        self.assertEqual(self.children.started(), 4)
        checks = [e["data"]["verdict"] for e in self.events(goal) if e.get("kind") == "guide_check"]
        self.assertEqual(checks, ["reject"])  # the final answer only

    def test_a_reject_given_beside_the_tester_stands_and_has_no_final_look(self):
        goal = self.approved(1)
        out = self.beside(goal, self.scripts(check="reject"))
        self.assertEqual((out.word, self.children.started()), ("guide_rejected", 3), self.out)

    def test_a_final_look_with_no_readable_answer_does_not_reach_review(self):
        goal = self.approved(1)
        self.make_env(self.scripts(), review_beside=True)
        self.children.final_scripts = [{"steps": [{"print": "nothing"}], "spend": 1}] * 2  # Q-1833: the one more ask is unreadable too
        out = gr.run_task(self.env, goal, "T-01")
        self.assertEqual(out.word, "result_unparsed", self.out)
        self.assertNotEqual(self.task_state(goal)[0], "in review")

    def caps(self, goal):
        return {e["data"]["role"]: e["data"]["cap_uu"] for e in self.events(goal) if e.get("kind") == "started"}

    def test_the_two_runs_at_once_share_what_the_task_has_left_and_the_final_look_has_room(self):
        goal = self.approved(1)
        self.make_env(self.scripts(), review_beside=True)
        run = gr._Run(self.env, goal, "T-01")
        self.assertEqual(run.side_room(), 30)  # the fixture: 30 UU for the task
        out = gr.run_task(self.env, goal, "T-01")
        self.assertEqual(out.exit, 0, self.out)
        starts = [(e["data"]["role"], e["data"]["cap_uu"]) for e in self.events(goal) if e.get("kind") == "started"]
        left = 30 - 10  # the builder of the fixture spends 10
        self.assertEqual(starts[1:3], [("tester", left // 2), ("check", left // 4)])
        self.assertGreaterEqual(starts[3][1], left // 4)  # the final look takes what is really left

    def test_with_less_than_four_left_the_old_order_runs(self):
        goal = self.approved(1)
        self.make_env(self.scripts(), review_beside=True)
        with mock.patch.object(gr._Run, "side_room", lambda self: 0):
            out = gr.run_task(self.env, goal, "T-01")
        self.assertEqual((out.exit, self.children.started()), (0, 3), self.out)
        self.assertFalse(any(LINE in line for line in self.out))

    def test_the_record_moves_once(self):
        goal = self.approved(1)
        self.beside(goal, self.scripts(tester=("fail",), check="reject"))
        ends = [k for k in self.logbook_kinds() if "failed" in k]
        self.assertEqual(len(ends), 1, ends)


class WhenNotTests(BesideCase):
    def test_off_is_one_after_the_other_as_before(self):
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", self.good_scripts())
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")))
        self.assertFalse(any(LINE in line for line in self.out))

    def test_one_helper_as_tester_and_guide_is_one_after_the_other(self):
        goal = self.approved(1)
        g = gs.read_goal(self.root, goal)
        g["tester"] = g["guide"]
        gs.write_goal(self.root, goal, g)
        self.make_env(self.good_scripts(), review_beside=True)
        run = gr._Run(self.env, goal, "T-01")
        calls = []
        run.tester_run = lambda: calls.append("tester")
        run.check_run = lambda: calls.append("check")
        run.review_side_by_side = lambda: calls.append("beside")
        run.review()
        self.assertEqual(calls, ["tester", "check"])

    def test_a_fix_try_keeps_the_old_order(self):
        self.assertIn("type(self) is _Run", gr._Run.review.__doc__ and __import__("inspect").getsource(gr._Run.review))


class PromptTests(unittest.TestCase):
    def packet(self):
        return gp.Packet("T-01", "Do the numbered piece of work now.", (), ("First check.", "Second check."), {}, 30,
                         "sonnet", "high", ("a.py",), 30)

    def test_beside_the_check_sees_the_acceptance_checks_and_no_verdict_or_evidence(self):
        packet = self.packet()
        text = gr.check_prompt(packet, "b", "a" * 40, 2, None, "n1")
        self.assertIn("1. First check.", text)
        self.assertIn("2. Second check.", text)
        self.assertIn("you do not see its verdicts", text)
        self.assertNotIn("->", text)
        after = gr.check_prompt(packet, "b", "a" * 40, 2, [(1, "pass", "Seen it."), (2, "pass", "Seen that.")], "n1")
        self.assertIn("1. First check. -> pass: Seen it.", after)
        self.assertNotIn(gr.FINAL_LOOK, after)

    def test_the_final_look_holds_the_testers_evidence_and_says_it_replaces_the_first_answer(self):
        text = gr.check_prompt(self.packet(), "b", "a" * 40, 2, [(1, "pass", "Seen it."), (2, "pass", "Seen that.")], "n1",
                               final=True)
        self.assertIn(gr.FINAL_LOOK, text)
        self.assertIn("2. Second check. -> pass: Seen that.", text)


if __name__ == "__main__":
    unittest.main()
