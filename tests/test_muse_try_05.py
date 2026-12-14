"""Muse try 5, step 1 (2026-12-14): every failed fix try records and prints its own cause.

A failed fix try writes one `fix_try` event that carries its own cause word, and
for `fix_scope` the out-of-scope path, for a block the fixed words of the block.
A try stopped by a rule keeps the same `Blocked:` line and fact as a first build.
The third try prints its own cause and then says the cap is reached; the record
still names `fix_cap`, so the count and the status line stay as they were.
"""

import unittest

from tests.goal import runsupport as rs
from tests.goal.test_blocked import DELETE, RULES, SHELL
from tests.goal.test_fix_try_runner import fix_builder
from tests.goal.test_goal_fix_run_cmd import RunCmdCase
from tests.test_goalpublish_tests import Publish
from umwayi import goallog
from umwayi import goalfix as gf
from umwayi import goalstate as gs

T1 = "T-01"
AT = "2026-12-14T00:00:00Z"


def ev(kind, **data):
    return {"n": 1, "at": AT, "kind": kind, "data": data, "crc": "00000000"}


def line(kind, data):
    return goallog.make_line(1, AT, kind, data)


class Step1CauseTests(RunCmdCase):
    """A failed fix try records its own cause and prints it; the cap names the cause first."""

    def datas(self, goal):
        return [e["data"] for e in self.events(goal) if e["kind"] == gf.FIX_TRY_KIND]

    def blocked_fix(self, goal, steps):
        (self.root / "rules.yaml").write_text(RULES, encoding="utf-8")
        return self.fix(goal, [{"steps": steps, "spend": 1}])

    def test_a_failed_try_records_its_own_cause(self):
        goal = self.failed_task()
        out = self.failing_try(goal, 1)
        self.assertEqual((out.state, out.word), ("failed", "check_failed"))
        self.assertEqual(self.datas(goal), [{"try_n": 1, "result": "failed", "cause": "check_failed"}])

    def test_a_fix_scope_try_records_the_path(self):
        goal = self.failed_task()
        files = {"umwayi/piece1.py": "x = 9\n", "rules.yaml": "rules: []\n"}
        out = self.fix(goal, [{"steps": fix_builder(1, files=files), "spend": 1},
                              {"steps": rs.tester_steps(), "spend": 1}, {"steps": rs.check_steps(), "spend": 1}])
        self.assertEqual(out.word, "fix_scope")
        self.assertEqual(self.datas(goal),
                         [{"try_n": 1, "result": "failed", "cause": "fix_scope", "path": "rules.yaml"}])
        self.assertIn("Cause: fix_scope.", self.last_state_entry().checked)

    def test_a_blocked_try_of_a_failed_task_records_the_fixed_words(self):
        goal = self.failed_task()
        out = self.blocked_fix(goal, [{"hook": DELETE, "exit_if_blocked": 2}])
        self.assertEqual((out.state, out.word), ("failed", "tool_blocked_by_rule"))
        blocked = {"rule": "kiro-no-delete", "answer": "No", "type": "tool_delete_file"}
        self.assertEqual(self.datas(goal),
                         [{"try_n": 1, "result": "failed", "cause": "tool_blocked_by_rule", "blocked": blocked}])
        checked = self.last_state_entry().checked
        self.assertIn("Cause: tool_blocked_by_rule.", checked)
        self.assertIn("Blocked: rule kiro-no-delete gave No for action type tool_delete_file.", checked)

    def test_a_blocked_try_in_review_keeps_the_blocked_line_and_the_try_goes_on(self):
        goal = self.in_review_task()
        out = self.blocked_fix(goal, [{"hook": SHELL}, {"exit": 0}])
        self.assertEqual((out.state, out.word), ("in review", "tool_blocked_by_rule"))
        blocked = {"rule": "kiro-ask-shell", "answer": "Ask me first", "type": "tool_execute_bash",
                   "command": "curl"}
        self.assertEqual(self.datas(goal)[0]["blocked"], blocked)
        self.assertIn("Blocked: rule kiro-ask-shell gave Ask me first for action type tool_execute_bash, "
                      "command word curl.", self.last_state_entry().checked)
        self.assertEqual(self.passing_try(goal, 2).state, "in review")

    def test_the_third_try_prints_its_own_cause_then_the_cap(self):
        goal = self.failed_task()
        for n in (1, 2):
            self.assertEqual(self.cmd(goal, self.failing(n)), 0, self.warned)
        self.assertEqual(self.cmd(goal, self.failing(3)), 3)
        self.assertIn("failed (check_failed)", self.warned[0])
        self.assertIn("cause fix_cap", self.warned[0])

    def test_the_cap_record_still_names_fix_cap(self):
        goal = self.failed_task()
        for n in (1, 2):
            self.failing_try(goal, n)
        out = self.failing_try(goal, 3)
        self.assertEqual((out.exit, out.state, out.reason, out.word), (3, "needs owner", "fix_cap", "fix_cap"))
        self.assertEqual(self.datas(goal)[-1]["cause"], "check_failed")
        self.assertIn("Cause: fix_cap.", self.last_state_entry().checked)

    def test_a_blocked_third_try_keeps_the_blocked_line_at_the_cap(self):
        goal = self.failed_task()
        (self.root / "rules.yaml").write_text(RULES, encoding="utf-8")
        for _ in range(gf.MAX_TRIES):
            out = self.fix(goal, [{"steps": [{"hook": DELETE, "exit_if_blocked": 2}], "spend": 1}])
        self.assertEqual((out.state, out.reason), ("needs owner", "fix_cap"))
        checked = self.last_state_entry().checked
        self.assertIn("Cause: fix_cap.", checked)
        self.assertIn("Blocked: rule kiro-no-delete gave No for action type tool_delete_file.", checked)
        self.assertEqual(self.record(goal)[gs.BLOCKED_KEY],
                         {"rule": "kiro-no-delete", "answer": "No", "type": "tool_delete_file"})


class Step1EventTests(unittest.TestCase):
    """The `fix_try` event holds a cause, a path and the fixed block words, and nothing else new."""

    def test_make_line_round_trips_cause_path_and_blocked(self):
        blocked = {"rule": "kiro-no-delete", "answer": "No", "type": "tool_delete_file"}
        for data in ({"try_n": 2, "result": "failed", "cause": "check_failed"},
                     {"try_n": 2, "result": "failed", "cause": "fix_scope", "path": "rules.yaml"},
                     {"try_n": 2, "result": "failed", "cause": "tool_blocked_by_rule", "blocked": blocked}):
            events, skipped = goallog.read(line("fix_try", data))
            self.assertEqual((skipped, len(events)), ([], 1))
            self.assertEqual(events[0]["data"], data)
            self.assertTrue(goallog.is_real(events[0]))

    def test_make_line_still_rejects_unknown_keys_and_bad_values(self):
        blocked = {"rule": "kiro-no-delete", "answer": "No", "type": "tool_delete_file"}
        bad = ({"try_n": 1, "result": "failed", "extra": 1},
               {"try_n": 1, "result": "failed", "cause": "fix_cap"},
               {"try_n": 1, "result": "failed", "cause": "not a cause!"},
               {"try_n": 1, "result": "failed", "cause": "check_failed", "path": "/abs/path"},
               {"try_n": 1, "result": "failed", "cause": "check_failed", "path": "a\nb"},
               {"try_n": 1, "result": "failed", "cause": "tool_blocked_by_rule",
                "blocked": dict(blocked, answer="Yes")},
               {"try_n": 1, "result": "failed", "cause": "tool_blocked_by_rule",
                "blocked": dict(blocked, extra="x")})
        for data in bad:
            with self.subTest(data=data), self.assertRaises(ValueError):
                goallog.make_line(1, AT, "fix_try", data)

    def test_try_results_counts_caused_events_and_ignores_unknown_keys(self):
        events = [ev(gf.FIX_TRY_KIND, try_n=1, result="failed", cause="check_failed"),
                  ev(gf.FIX_TRY_KIND, try_n=2, result="failed", cause="fix_scope", path="rules.yaml"),
                  ev(gf.FIX_TRY_KIND, try_n=3, result="passed"),
                  ev(gf.FIX_TRY_KIND, try_n=4, result="failed", extra=1),
                  ev("check_result", n=1, verdict="fail")]
        self.assertEqual(gf.try_results(events), ["failed", "failed", "passed"])
        self.assertEqual(gf.failed_tries(events), 2)
        self.assertEqual(gf.try_count(events), 3)

    def test_last_cause_reads_the_last_failed_try(self):
        self.assertIsNone(gf.last_cause([]))
        self.assertIsNone(gf.last_cause([ev(gf.FIX_TRY_KIND, try_n=1, result="failed")]))
        self.assertIsNone(gf.last_cause([ev(gf.FIX_TRY_KIND, try_n=1, result="failed", cause="fix_cap")]))
        events = [ev(gf.FIX_TRY_KIND, try_n=1, result="failed", cause="check_failed"),
                  ev(gf.FIX_TRY_KIND, try_n=2, result="passed"),
                  ev(gf.FIX_TRY_KIND, try_n=3, result="failed", cause="fix_scope", path="rules.yaml")]
        self.assertEqual(gf.last_cause(events), "fix_scope")


class Step1PublishTests(Publish):
    """A failure after publish merged main records its own cause too."""

    def test_publish_failure_records_the_own_cause(self):
        goal = self.reviewed()
        code, _out, _err = self.publish(goal)
        self.assertEqual(code, 2)
        datas = [e["data"] for e in self.events(goal) if e["kind"] == gf.FIX_TRY_KIND]
        self.assertEqual(datas, [{"try_n": 1, "result": "failed", "cause": "check_failed"}])


if __name__ == "__main__":
    unittest.main()
