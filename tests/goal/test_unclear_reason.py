"""G-0013 T-01: a task that ends in needs owner records its cause word as a cause fact, as a failed task does (W55a), and
goal status and goal report show it. For check_unclear both also show the numbers of the unclear checks, read from the
check_result events: numbers only, never the tester's evidence."""

import unittest

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import goal as gl
from umwayi import goalpacket as gp
from umwayi import goalrun as gr
from umwayi import goalstate as gs

SECRET = "G0013-SECRET-evidence-never-shown"
CHECKS = 8
UNCLEAR = (1, 7)


def plan_with_checks(n):
    line = cs.plan_line()
    line["body"]["tasks"][0]["checks"] = [f"Check number {i} of the piece can be answered pass or fail." for i in range(1, n + 1)]
    return line


def tester_with_unclear(n, unclear, evidence=SECRET):
    checks = [{"n": i, "verdict": "unclear" if i in unclear else "pass",
               "evidence": evidence if i in unclear else f"Looked at check {i} closely."} for i in range(1, n + 1)]
    return [{"result": "UMWAYI-RESULT", "body": {"checks": checks}}]


class UnclearCase(cs.CmdCase):
    def goal_with_checks(self, n=CHECKS):
        code = self.call("start", cs.GOAL_TEXT, "claude-guide", 20, scripts=[{"steps": [plan_with_checks(n)], "spend": 5}])
        self.assertEqual(code, 0, self.err)
        goal = gs.list_goals(self.root)[-1]
        self.assertEqual(self.g_approve(goal), 0, self.err)
        return goal

    def run_unclear(self, unclear=UNCLEAR, n=CHECKS):
        goal = self.goal_with_checks(n)
        code = self.call("run", goal, scripts=[{"steps": rs.builder_steps("G-0001", "T-01"), "spend": 3},
                                               {"steps": tester_with_unclear(n, unclear), "spend": 2}])
        self.assertEqual(code, 3, self.err)
        return goal

    def text_of(self, name, goal):
        self.out.clear()
        self.assertEqual(self.call(name, goal), 0, self.err)
        return "\n".join(self.out)


class CauseFactTests(UnclearCase):
    def test_an_unclear_check_records_the_cause_fact_check_unclear(self):
        goal = self.run_unclear()
        self.assertEqual(self.task_state(goal), ("needs owner", "unclear"))
        tv = gs.view(self.root)[goal].tasks["T-01"]
        self.assertEqual((tv.state, tv.cause), ("needs owner", "check_unclear"))
        self.assertRegex(self.logbook_text(), r"running to needs owner \(reason unclear\)[\s\S]*Cause: check_unclear\.")

    def test_the_recorded_word_is_a_key_of_causes(self):
        goal = self.run_unclear()
        cause = gs.view(self.root)[goal].tasks["T-01"].cause
        self.assertIn(cause, gp.CAUSES)
        self.assertEqual(gp.CAUSES[cause], ("needs owner", "unclear"))

    def test_a_failed_task_keeps_its_cause_fact(self):
        goal = cs.CmdCase.g_approved(self)
        code = self.call("run", goal, scripts=[{"steps": rs.builder_steps("G-0001", "T-01"), "spend": 3},
                                               {"steps": rs.tester_steps(("fail",)), "spend": 2}])
        self.assertEqual(code, 2, self.err)
        tv = gs.view(self.root)[goal].tasks["T-01"]
        self.assertEqual((tv.state, tv.cause), ("failed", "check_failed"))


class FinishFactsTests(unittest.TestCase):
    """The facts `finish` gives the move, without a real run."""

    def run_finish(self, cause, **kw):
        class Fake(gr._Run):
            def __init__(self):
                self.worktree, self.base = None, None
                self.seen = None

            def move(self, new, reason, **kw):
                self.seen = (new, reason, kw)

        r = Fake()
        with self.assertRaises(gr._Done) as cm:
            r.finish(cause, **kw)
        return r.seen, cm.exception.outcome

    def test_needs_owner_gets_a_cause_fact(self):
        (new, reason, kw), outcome = self.run_finish("check_unclear")
        self.assertEqual((new, reason, outcome.exit), ("needs owner", "unclear", 3))
        self.assertEqual(kw["facts"], [("cause", {"word": "check_unclear"})])

    def test_a_blocked_fact_is_kept_next_to_the_cause(self):
        b = {"rule": "none", "answer": "Ask me first", "type": "tool_bash"}
        blocked = gs.blocked_fact(b)
        (_new, _reason, kw), _o = self.run_finish("tool_blocked_by_rule", facts=[blocked], blocked=b)
        self.assertEqual(kw["facts"], [blocked, ("cause", {"word": "tool_blocked_by_rule"})])
        self.assertEqual(kw["blocked"], b)
        gs._checked(kw["facts"])  # both facts make one checked line of the fixed shapes

    def test_a_cause_fact_already_given_is_not_doubled(self):
        given = [("cause", {"word": "broker_lost"})]
        (_new, _reason, kw), _o = self.run_finish("broker_lost", facts=list(given))
        self.assertEqual(kw["facts"], given)

    def test_every_needs_owner_cause_makes_a_valid_fact(self):
        for cause, (state, _reason) in gp.CAUSES.items():
            if state != "needs owner":
                continue
            with self.subTest(cause=cause):
                (_new, _reason2, kw), _o = self.run_finish(cause)
                words = [d["word"] for name, d in kw["facts"] if name == "cause"]
                self.assertEqual(words, [cause])
                self.assertIn(words[0], gp.CAUSES)
                gs._checked(kw["facts"])

    def test_an_unknown_cause_is_refused(self):
        with self.assertRaises(ValueError):
            self.run_finish("not_a_cause")


class StatusAndReportTests(UnclearCase):
    def test_status_shows_the_cause_and_the_unclear_checks(self):
        goal = self.run_unclear()
        text = self.text_of("status", goal)
        self.assertIn("Task T-01  needs owner (unclear: check_unclear)", text)
        self.assertIn("  Unclear checks: 1, 7", text.split("\n"))

    def test_report_shows_the_cause_and_the_unclear_checks(self):
        goal = self.run_unclear()
        text = self.text_of("report", goal)
        self.assertIn("## T-01: needs owner (unclear)", text)
        self.assertIn("- Cause: check_unclear", text)
        self.assertIn("- Unclear checks: 1, 7", text.split("\n"))

    def test_the_unclear_line_holds_numbers_only(self):
        goal = self.run_unclear()
        for name in ("status", "report"):
            with self.subTest(command=name):
                text = self.text_of(name, goal)
                self.assertNotIn(SECRET, text)
                lines = [ln for ln in text.split("\n") if "Unclear checks:" in ln]
                self.assertEqual(len(lines), 1)
                self.assertRegex(lines[0], r"^(  |- )Unclear checks: \d+(, \d+)*$")
        self.assertNotIn(SECRET, self.logbook_text())

    def test_a_single_unclear_check(self):
        goal = self.run_unclear(unclear=(3,), n=4)
        self.assertIn("  Unclear checks: 3", self.text_of("status", goal).split("\n"))

    def test_no_unclear_line_for_another_cause(self):
        goal = cs.CmdCase.g_approved(self)
        self.call("run", goal, scripts=[{"steps": rs.builder_steps("G-0001", "T-01"), "spend": 3},
                                        {"steps": rs.tester_steps(("fail",)), "spend": 2}])
        for name in ("status", "report"):
            self.assertNotIn("Unclear checks", self.text_of(name, goal))

    def test_a_guide_unclear_shows_its_cause_and_no_unclear_line(self):
        goal = cs.CmdCase.g_approved(self)
        code = self.call("run", goal, scripts=[{"steps": rs.builder_steps("G-0001", "T-01"), "spend": 3},
                                               {"steps": rs.tester_steps(), "spend": 2},
                                               {"steps": rs.check_steps("unclear"), "spend": 1}])
        self.assertEqual(code, 3, self.err)
        self.assertIn("needs owner (unclear: guide_unclear)", self.text_of("status", goal))
        report = self.text_of("report", goal)
        self.assertIn("- Cause: guide_unclear", report)
        self.assertNotIn("Unclear checks", report)


class UnclearNumbersTests(unittest.TestCase):
    """The reader of the check_result events, on its own."""

    def ev(self, kind, **data):
        return {"kind": kind, "data": data, "at": "2026-12-08T00:00:00Z"}

    def test_only_the_last_tester_run_counts(self):
        events = [self.ev("started", role="tester", agent="kiro-test"), self.ev("check_result", n=2, verdict="unclear"),
                  self.ev("started", role="builder", agent="claude-build"),
                  self.ev("started", role="tester", agent="kiro-test"), self.ev("check_result", n=1, verdict="unclear"),
                  self.ev("check_result", n=2, verdict="pass"), self.ev("check_result", n=7, verdict="unclear")]
        self.assertEqual(gl._unclear_checks(events), [1, 7])
        self.assertEqual(gl._unclear_line("check_unclear", events), "Unclear checks: 1, 7")

    def test_no_line_for_another_cause(self):
        events = [self.ev("check_result", n=1, verdict="unclear")]
        self.assertIsNone(gl._unclear_line("guide_unclear", events))
        self.assertIsNone(gl._unclear_line(None, events))

    def test_a_number_that_is_not_a_whole_number_is_left_out(self):
        events = [self.ev("check_result", n="1; rm", verdict="unclear"), self.ev("check_result", n=True, verdict="unclear"),
                  self.ev("check_result", n=4, verdict="unclear")]
        self.assertEqual(gl._unclear_checks(events), [4])


if __name__ == "__main__":
    unittest.main()
