"""G-0495 (owner, 2026-12-23): a wait that is a gap becomes one queue task row for main goal creation; a never-panel wait does not.
Planted root, no network, no helper: the state moves, the queue and the logbook are the real ones."""
from unittest import mock

from tests.test_panel_approves import Case
from umwayi import gapfeed, goalstate as gs, needsyou, taskqueue


class GapFeedTests(Case):
    def setUp(self):
        super().setUp()
        self.said = []
        p = mock.patch.object(gapfeed, "say", self.said.append)
        p.start()
        self.addCleanup(p.stop)

    def gaps(self):
        return [r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title]

    def park(self, reason, goal=None, facts=None):
        goal = goal or self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", reason, when=self.when, now=self.clock(), facts=facts)
        return goal

    def test_a_leftover_parks_and_one_row_is_added_once(self):
        goal = self.park("leftover")
        rows = self.gaps()
        self.assertEqual(len(rows), 1, self.said)
        self.assertEqual(rows[0].title, "%s T-01 parked as leftover: %s" % (goal, gapfeed.FIX["leftover"]))
        self.assertEqual(self.said, ["Gap queued: %s for goal %s task T-01 (reason leftover)" % (rows[0].id, goal)])
        gs.change_state(self.root, goal, "T-01", "queued", "answered", when=self.when, now=self.clock())
        self.park("leftover", goal)
        self.assertEqual(len(self.gaps()), 1)
        self.assertEqual(len(self.said), 1)

    def test_the_cause_fact_names_the_word_and_the_title_is_short(self):
        goal = self.park("unclear", facts=[("cause", {"word": "check_unclear"})])
        self.assertIn("parked as check_unclear: make its checks decisive", self.gaps()[0].title)
        self.assertLessEqual(len(gapfeed.title(goal, "T-01", "check_unclear")), taskqueue.MAX_TITLE)

    def test_a_never_panel_reason_adds_no_row(self):
        for reason, facts in (("busy", None), ("dirty", None), ("config", None), ("pr_closed", None),
                              ("ask", [("cause", {"word": "budget_said_ask"})]),
                              ("unclear", [("cause", {"word": "guard_file_changed"})]), ("unclear", None)):
            self.park(reason, facts=facts)
        self.assertEqual(self.gaps(), [])
        self.assertEqual(self.said, [])

    def test_the_never_panel_check_is_the_table_of_needsyou(self):
        for cause, row in needsyou.TABLE.items():
            self.assertEqual(gapfeed.feedable(cause), row[0] == needsyou.PANEL, cause)

    def test_a_failed_queue_write_does_not_stop_the_loop(self):
        with mock.patch.object(taskqueue, "add_row", side_effect=OSError("disk")):
            goal = self.park("leftover")
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")
        self.assertEqual(self.gaps(), [])
        self.assertIn("Gap not queued", self.said[0])

    def test_at_most_five_open_rows(self):
        for i in range(7):
            gapfeed.feed(self.root, "G-%04d" % (7000 + i), "T-01", "leftover", None, self.when)
        self.assertEqual(len(self.gaps()), gapfeed.MAX_OPEN)


class FailedFeedTests(GapFeedTests):
    """G-0502: a task that stays failed becomes one queue row, as a wait does."""

    def test_the_owner_named_reasons_have_a_fixed_text_and_one_row_each(self):
        for reason in ("scope", "builder"):
            row = gapfeed.feed_failed(self.root, "G-M0011", "T-0" + str(len(self.gaps()) + 1), reason, False, self.when)
            self.assertIsNotNone(row, reason)
        self.assertEqual([r.title for r in self.gaps()],
                         ["G-M0011 T-01 parked as failed_scope: re-plan the task so its files cover the change",
                          "G-M0011 T-02 parked as failed_builder: re-plan the task smaller, or run it with another builder"])
        self.assertIsNone(gapfeed.feed_failed(self.root, "G-M0011", "T-01", "scope", False, self.when), "once")

    def test_a_reached_cap_feeds_fix_cap_whatever_the_reason(self):
        gapfeed.feed_failed(self.root, "G-M0011", "T-01", "tests", True, self.when)
        self.assertEqual(self.gaps()[0].title, "G-M0011 T-01 parked as fix_cap: %s" % gapfeed.FIX["fix_cap"])

    def test_money_and_the_rules_are_never_fed(self):
        for reason in ("budget", "readonly", "nothing"):
            self.assertIsNone(gapfeed.feed_failed(self.root, "G-M0011", "T-01", reason, False, self.when), reason)
        self.assertEqual(self.gaps(), [])

    def test_the_cap_of_five_holds_for_failed_rows_too(self):
        for i in range(7):
            gapfeed.feed_failed(self.root, "G-%04d" % (7000 + i), "T-01", "scope", False, self.when)
        self.assertEqual(len(self.gaps()), gapfeed.MAX_OPEN)
