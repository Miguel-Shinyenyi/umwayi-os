"""Q-1437 (G-0703d): in shadow mode an ask nobody answered is renewed ONCE through the `Approval renewed` logbook entry; a renewed ask
that still has no answer ends in the old terminal stop with a named line. Real code in a planted root; only the clock moves."""
from tests.goal.goalsupport import GoalCase
from umwayi import goalstate as gs, logbook, taskqueue

H = 3600
SHADOW = "# Goal\n\n## Current module\n`Shadow mode`\n"


class AskRenewalTests(GoalCase):
    def parked(self, shadow=True):
        if shadow:
            (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        goal = self.approved()
        self.move(goal, "T-01", "needs owner", "ask")
        return goal

    def deny(self, notes=None):
        for r in taskqueue.open_tasks(self.root):  # the panel's own work is over: a gap row it still works on holds the ask
            taskqueue.close(self.root, r.id, self.when, reason="test: no panel work")
        return gs.deny_expired(self.root, when=self.when, now=self.clock(), notes=notes)

    def renewals(self):
        return [e for e in logbook.read_checked(self.root) if "Approval renewed" in e.added]

    def test_the_first_expiry_renews_instead_of_stopping(self):
        goal = self.parked()
        self.clock.advance(2 * H + gs.PANEL_GRACE_S + 5)
        notes = []
        self.assertEqual(self.deny(notes), [])
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["approval"]["renewed"]), ("needs owner", True))
        self.assertGreater(t["approval"]["deadline"], self.clock())
        self.assertEqual(len(self.renewals()), 1)
        self.assertEqual(len(notes), 1)
        self.assertIn("renewed once", notes[0])
        gs.view(self.root)  # the logbook still parses

    def test_the_renewed_ask_takes_the_panels_answer(self):
        goal = self.parked()
        self.clock.advance(2 * H + gs.PANEL_GRACE_S + 5)
        self.deny()
        self.clock.advance(2 * H + 5)
        gs.answer_approval(self.root, goal, "T-01", "yes", when=self.when, now=self.clock(), panel=True)
        self.assertEqual(self.state(goal, "T-01"), "queued")

    def test_a_second_expiry_of_a_wait_that_is_the_owners_alone_stops_with_a_named_line(self):
        """G-0706b (NEW-A-08): a wait the panel may decide is never denied by the timer (tests/test_g0706b_panel_fixes.py); money, a key or a guard file still is."""
        from unittest import mock
        from umwayi import needsyou
        goal = self.parked()
        self.clock.advance(2 * H + gs.PANEL_GRACE_S + 5)
        self.deny()
        self.clock.advance(2 * H + gs.PANEL_GRACE_S + 5)
        notes = []
        with mock.patch.object(needsyou, "owner_cause", lambda root, goal, task, reason, shadow=False: "money"):
            self.assertEqual(self.deny(notes), [(goal, "T-01")])
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("stopped", "unanswered"))
        self.assertEqual(len(self.renewals()), 1)
        self.assertEqual(len(notes), 1)
        self.assertIn("still has no answer", notes[0])

    def test_outside_shadow_mode_nothing_is_renewed(self):
        goal = self.parked(shadow=False)
        self.clock.advance(24 * H + 5)
        self.assertEqual(self.deny(), [(goal, "T-01")])
        self.assertEqual(self.renewals(), [])

    def test_repair_restores_the_renewal_after_a_crash_between_entry_and_file(self):
        goal = self.parked()
        self.clock.advance(2 * H + gs.PANEL_GRACE_S + 5)
        self.deny()
        path = gs.goal_dir(self.root, goal) / "T-01.json"
        t = gs.read_task(self.root, goal, "T-01")
        t["approval"].pop("renewed")
        t["approval"]["deadline"] -= 3 * H
        path.write_bytes(gs._dump(t, gs.MAX_TASK_FILE))
        self.assertIn(f"{goal} T-01 ask deadline", gs.repair(self.root, when=self.when, now=self.clock()))
        self.assertTrue(gs.read_task(self.root, goal, "T-01")["approval"]["renewed"])

    def test_a_second_renewal_entry_is_refused_by_the_parser(self):
        goal = self.parked()
        self.clock.advance(2 * H + gs.PANEL_GRACE_S + 5)
        self.deny()
        t = gs.read_task(self.root, goal, "T-01")
        again = gs.approval_renewed_entry(self.when, goal, "T-01", t["reason"], gs._dt(self.clock() + H))
        with self.assertRaises(gs.EntryError):
            gs.parse_entries(list(logbook.read_checked(self.root)) + [again])
