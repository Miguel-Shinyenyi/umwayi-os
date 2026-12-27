"""G-0639 (R7 of the e2e29 review): a CI rerun that GitHub refuses.

The old text said `not accepted ... rerun it yourself` and, one pass later, `the rerun has no result yet`. Both were wrong:
no rerun was running, and nobody is asked in a mode with no user. Now the refusal is recorded (step rerun_refused), the line
names GitHub's reason word, the next pass takes the one fix try on its own, and a pull request that the panel handed to the
owner neither holds back the other tasks nor gets an `is open` notice after the `goes to you` notice."""
import unittest

from deploy import notify, rootstate as rs
from tests.goal import test_goal_ci as tgc
from umwayi import goalci, goallog, goalpr, logbook


class RefusedRerunTests(tgc.CiCase):
    def refuse(self):
        self.github.broken = {"rerun"}
        self.look()

    def test_the_refusal_is_said_with_its_reason_and_no_one_is_asked(self):
        self.refuse()
        text = "\n".join(self.said)
        self.assertIn("GitHub did not accept the rerun of pull request #7", text)
        self.assertIn("reason ", text)
        self.assertIn("nothing is asked of you", text)
        self.assertNotIn("rerun it yourself", text)
        self.assertEqual(self.ci_steps(), ["rerun", "rerun_refused", "fix"])  # G-0714c (E40-11): the fix try is taken in the same pass
        self.assertIn("is completed with failure (attempt 1)", text)  # G-0714c: the real state of the refused run

    def test_the_fix_try_starts_in_the_pass_of_the_refusal_and_the_next_pass_never_says_the_rerun_has_no_result(self):  # G-0714c (E40-11)
        self.github.broken = {"rerun"}
        self.look(self.fix_scripts(("pass",)))
        self.assertGreater(self.children.started(), 0)
        self.said.clear()
        self.look(held=set())
        text = "\n".join(self.said)
        self.assertNotIn("has no result yet", text)
        self.assertEqual(len(self.github.made("rerun")), 1)

    def test_an_accepted_rerun_still_waits_for_its_result(self):
        self.look()
        self.said.clear()
        self.look()
        self.assertIn("has no result yet", "\n".join(self.said))
        self.assertEqual(self.ci_steps(), ["rerun"])


class OwnerPullRequestTests(tgc.CiCase):
    def vote(self, result, number=tgc.PR):
        logbook.append(self.root, logbook.Entry(
            self.when, "panel", f"Panel vote on pull request #{number}: a accept; b reject (wrong_behaviour); round 1; result {result}",
            "x", "Nothing was merged, approved or answered by this entry."))

    def test_a_failed_pull_request_holds_the_start_back_without_a_panel_vote(self):
        self.github.run = {"status": "completed", "conclusion": "failure", "attempt": 1}
        found = goalci.start_block_of(self.ctx())
        self.assertIsNotNone(found)
        self.assertEqual(found[1], tgc.PR)

    def test_a_pull_request_the_panel_gave_to_the_owner_holds_nothing_back(self):
        self.vote("owner")
        self.assertTrue(goalpr.panel_gave_to_owner(self.root, tgc.PR))
        self.assertIsNone(goalci.start_block_of(self.ctx()))

    def test_only_the_newest_vote_counts(self):
        self.vote("owner")
        self.vote("reject")
        self.assertFalse(goalpr.panel_gave_to_owner(self.root, tgc.PR))
        self.assertIsNotNone(goalci.start_block_of(self.ctx()))

    def test_a_vote_on_another_pull_request_does_not_count(self):
        self.vote("owner", number=70)
        self.assertFalse(goalpr.panel_gave_to_owner(self.root, tgc.PR))


class OneNoticeTests(unittest.TestCase):
    def test_no_is_open_notice_for_a_pull_request_the_panel_gave_to_the_owner(self):
        task = ("G-0001", "T-01")
        base = dict(kill=False, spent_uu=0, owner_rows=(), tasks={task: "in review"}, plans=(), pulls={task: 563})
        new = rs.RootState(**base, owner_pulls=(563,))
        self.assertEqual([m.key for m in notify.events("toy", "2026-12-25", None, new, 100)], [])
        plain = rs.RootState(**base)
        self.assertEqual([m.key for m in notify.events("toy", "2026-12-25", None, plain, 100)], ["pull:563"])


if __name__ == "__main__":
    unittest.main()
