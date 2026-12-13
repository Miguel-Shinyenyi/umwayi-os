"""G-0033 T-01: the fix reader takes a task in review, counts its tries from its fix try events and refuses a fourth
try with the cause fix_cap (docs/goal-fix-loop-design.md, part 2: the cap)."""

import unittest

from tests.goal import goalsupport
from umwayi import goalfix as gf
from umwayi import goallog
from umwayi import goalpacket as gp
from umwayi import goalstate as gs

GOAL = "G-0012"
TIP = "0123456789abcdef0123456789abcdef01234567"
SENTENCE = "Fix the failing checks of task T-01 of goal G-0012."


def packet():
    return {"id": "T-01", "goal": "Do the numbered piece of work number 1 now.", "context": ["docs/goals.md"],
            "checks": [f"Check number {i} of the piece can be answered pass or fail." for i in range(1, 4)],
            "outcome": {"status_file": f"docs-parts/status-log/{GOAL}-T-01.md",
                        "limits_file": f"docs-parts/known-limits/{GOAL}-T-01.md", "branch": "umwayi/g-0012-t-01"},
            "size": 40, "model": "sonnet", "effort": "high", "files": ["umwayi/piece1.py", "tests/goal/test_piece1.py"],
            "budget_uu": 30}


def record(state="in review", reason="checked", branch="umwayi/g-0012-t-01", tip=TIP):
    return {"version": 1, "id": "T-01", "state": state, "reason": reason, "seq": 3, "dropped": False,
            "packet": packet(), "sha256": "", "approval": None, "base": "", "branch": branch,
            "tip": tip, "commit": "", "spent_uu": 7}


def ev(kind, **data):
    return {"n": 1, "at": "2026-12-08T00:00:00Z", "kind": kind, "data": data, "crc": "00000000"}


def tries(*results):
    return [ev(gf.FIX_TRY_KIND, try_n=i, result=r) for i, r in enumerate(results, 1)]


class InReviewTests(unittest.TestCase):
    def test_in_review_with_branch_and_tip_gets_the_fix_sentence(self):
        # G-0057: the fix sentence names failing checks, so it goes with a failed check; with none recorded the packet keeps the
        # task's own goal and the fix holds a finish line (see tests/goal/test_goalfix_finish.py)
        out = gf.fix_packet(GOAL, record(), [ev("check_result", n=1, verdict="fail")])
        self.assertEqual(out["packet"]["goal"], SENTENCE)
        self.assertEqual(gp.packet_from_dict(out["packet"]).goal, SENTENCE)
        fix = out["fix"]
        self.assertEqual((fix["state"], fix["reason"], fix["branch"], fix["tip"], fix["try_n"]),
                         ("in review", "checked", "umwayi/g-0012-t-01", TIP, 1))

    def test_in_review_without_a_valid_branch_or_tip_is_refused(self):
        for branch, tip in (("", TIP), ("main", TIP), ("umwayi/g-0012-t-01", ""), ("umwayi/g-0012-t-01", "xyz"),
                            (None, None)):
            with self.subTest(branch=branch, tip=tip):
                with self.assertRaises(ValueError):
                    gf.fix_packet(GOAL, record(branch=branch, tip=tip))


class TryCountTests(unittest.TestCase):
    def test_no_fix_try_events_is_try_1(self):
        self.assertEqual(gf.try_count(()), 1)
        self.assertEqual(gf.try_count(None), 1)
        self.assertEqual(gf.fix_packet(GOAL, record("failed", "tester"))["fix"]["try_n"], 1)

    def test_the_try_is_failed_tries_plus_1(self):
        self.assertEqual(gf.try_count(tries("failed")), 2)
        self.assertEqual(gf.try_count(tries("failed", "failed")), 3)
        self.assertEqual(gf.fix_packet(GOAL, record("failed", "tester"), tries("failed", "failed"))["fix"]["try_n"], 3)

    def test_a_try_given_as_none_is_still_refused(self):
        with self.assertRaises(ValueError):
            gf.fix_packet(GOAL, record(), (), None)

    def test_a_passed_try_and_other_events_do_not_count(self):
        events = tries("passed") + [ev("check_result", n=1, verdict="fail"),
                                    ev(gf.FIX_TRY_KIND, try_n=2, result="maybe"),
                                    ev(gf.FIX_TRY_KIND, try_n=True, result="failed"),
                                    ev(gf.FIX_TRY_KIND, try_n=2, result="failed", extra=1),
                                    {"kind": gf.FIX_TRY_KIND, "data": "failed"}, "junk"]
        self.assertEqual(gf.try_count(events), 1)


class CapTests(unittest.TestCase):
    def test_three_failed_tries_are_refused_with_fix_cap(self):
        for state, reason in (("failed", "tester"), ("needs owner", "unclear"), ("in review", "checked")):
            with self.subTest(state=state):
                with self.assertRaises(ValueError) as cm:
                    gf.fix_packet(GOAL, record(state, reason), tries("failed", "failed", "failed"))
                self.assertEqual(str(cm.exception), "fix_cap")

    def test_an_explicit_try_does_not_pass_the_cap(self):
        with self.assertRaises(ValueError):
            gf.fix_packet(GOAL, record(), tries("failed", "failed", "failed"), 1)

    def test_fix_cap_is_a_needs_owner_reason_and_a_cause(self):
        self.assertIn("fix_cap", gp.REASONS["needs owner"])
        self.assertEqual(gp.reason_for("fix_cap"), ("needs owner", "fix_cap"))
        self.assertTrue(gp.can_move("running", "needs owner"))

    def test_a_needs_owner_task_with_reason_fix_cap_gets_no_packet(self):
        with self.assertRaises(ValueError):
            gf.fix_packet(GOAL, record("needs owner", "fix_cap"))

    def test_queued_running_and_merged_tasks_get_no_packet(self):
        # ("queued", "answered") left this list on 2026-12-13: an answered task that holds an open pull request gets
        # a fix try (tests/goal/test_rejects_reach_builder.py, AnsweredHolderTests)
        for state, reason in (("queued", "approved"), ("running", "start"),
                              ("merged", "observed"), ("merged", "declared")):
            with self.subTest(state=state, reason=reason):
                with self.assertRaises(ValueError):
                    gf.fix_packet(GOAL, record(state, reason))


class ReadFixTests(goalsupport.GoalCase):
    def test_read_fix_of_a_failed_task_with_no_fix_try_events_is_try_1(self):
        goal = self.approved(n=1)
        self.move(goal, "T-01", "running", "start")
        w = goallog.Writer(gs.events_path(self.root, goal, "T-01"), self.clock).open()
        w.append("check_result", {"n": 1, "verdict": "fail"})
        self.move(goal, "T-01", "failed", "tester")
        out = gf.read_fix(self.root, goal, "T-01")
        self.assertEqual(out["fix"]["try_n"], 1)
        self.assertEqual(out["packet"]["goal"], f"Fix the failing checks of task T-01 of goal {goal}.")

    def test_read_fix_refuses_a_queued_task(self):
        goal = self.approved(n=1)
        with self.assertRaises(ValueError):
            gf.read_fix(self.root, goal, "T-01")


if __name__ == "__main__":
    unittest.main()
