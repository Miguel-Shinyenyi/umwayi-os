"""G-0644 (R12): an ask nobody answered in 24 h goes to the panel in shadow mode instead of stopping the goal; a halted goal is told once per slice."""
import unittest

from tests.goal.goalsupport import GoalCase
from umwayi import goalloop, goalstate as gs

H = 3600
SHADOW = "# Goal\n\n## Current module\n`Shadow mode`\n"


class Ctx:
    def __init__(self, root, now):
        self.root, self.now, self.said = root, now, []

    def say(self, line):
        self.said.append(line)


class UnansweredTests(GoalCase):
    def waiting(self, shadow=True):
        if shadow:
            (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        goal = self.approved()
        self.move(goal, "T-01", "needs owner", "ask")
        return goal

    def test_without_shadow_the_ask_is_denied_at_24_h(self):
        goal = self.waiting(shadow=False)
        self.clock.advance(24 * H)
        self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock()), [(goal, "T-01")])

    def test_in_shadow_the_ask_goes_to_the_panel_for_24_h_more(self):
        goal = self.waiting()
        self.clock.advance(gs.SHADOW_WAIT_HOURS * H + 5)  # G-0687d (on purpose): a shadow ask is due in 2 h, not 24 h; the panel then has PANEL_GRACE_S more
        self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock()), [])
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")
        self.assertEqual(gs.with_panel(self.root, self.clock()), [(goal, "T-01")])
        ctx = Ctx(self.root, self.clock())
        st = goalloop._State()
        goalloop._hand_to_panel(ctx, st)
        goalloop._hand_to_panel(ctx, st)
        self.assertEqual(len(ctx.said), 1)  # once
        self.assertIn("goes to the panel", ctx.said[0])

    def test_the_panel_answers_late_and_a_person_does_not_get_the_extra_time(self):
        goal = self.waiting()
        self.clock.advance(gs.SHADOW_WAIT_HOURS * H + gs.PANEL_GRACE_S // 2)  # G-0687d (on purpose): 2 h deadline in shadow mode, not 24 h  # G-0686b: the panel's extra time is 6 h now (it was 24 h), so the pin names a time inside it
        with self.assertRaises(gs.GoalError):
            gs.answer_approval(self.root, goal, "T-01", "yes", when=self.when, now=self.clock())
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")  # a refusal denies nothing yet
        gs.answer_approval(self.root, goal, "T-01", "yes", when=self.when, now=self.clock(), panel=True)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "queued")

    def test_after_48_h_it_is_denied_as_before(self):
        goal = self.waiting()
        # G-0681c (on purpose): a wait the panel still works on (its gap row is open) is not denied by the timer (`gapfeed.panel_holds`, bounded by
        # the row's own rounds and lease). The denial of 48 h stands for a wait nobody works on: its gap row is closed here.
        from umwayi import taskqueue
        from umwayi import gapfeed
        self.clock.advance(48 * H)
        # G-0688a: the row is set up here, so the assertion below never depends on what the fixture left open (it was inside an `if`)
        taskqueue.add_once(self.root, "task", gapfeed.title(goal, "T-01", "ask"), "the panel works on this wait", self.when)
        self.assertTrue(taskqueue.open_tasks(self.root))
        # the flipped pin: while a gap row of the wait is open the timer never denies it, at any age
        self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock()), [])
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")
        for r in taskqueue.open_tasks(self.root):
            taskqueue.close(self.root, r.id, self.when, reason="test: the panel no longer works on it")
        # Q-1437 (on purpose): in shadow mode the first expiry renews the ask once; the second one is the old denial
        self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock()), [])
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")
        self.clock.advance(48 * H)
        from unittest import mock
        with mock.patch("umwayi.needsyou.owner_cause", lambda root, goal, task, reason, shadow=False: "money"):  # G-0706b: only a wait of the owner's alone is denied again
            self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock()), [(goal, "T-01")])
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("stopped", "unanswered"))
        with self.assertRaises(gs.GoalError):
            gs.answer_approval(self.root, goal, "T-01", "yes", when=self.when, now=self.clock(), panel=True)


class HaltedOnceTests(unittest.TestCase):
    def test_note_once_keys_say_a_halted_goal_once_per_loop_state(self):
        ctx, st = Ctx("r", 1), goalloop._State()
        for _ in range(3):
            st.note_once(ctx, ("halted", "G-M0011", "T-01", "failed", "scope"), "Loop: goal G-M0011 ... is halted.")
        self.assertEqual(len(ctx.said), 1)
        st2 = goalloop._State(shared=st.said)  # a second loop of the same slice
        st2.note_once(ctx, ("halted", "G-M0011", "T-01", "failed", "scope"), "again")
        self.assertEqual(len(ctx.said), 1)


if __name__ == "__main__":
    unittest.main()
