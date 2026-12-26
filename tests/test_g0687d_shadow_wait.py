"""G-0687d (owner, chat 2026-12-26): in shadow mode an ask is due in 2 h, not 24 h; a task held by the worktree cap files no gap row and is queued again
by the loop once a tree is free. Real code in a planted root; only the clock and the git cap read are stood in. Each test fails on the code before."""
import types
from unittest import mock

from tests.goal.goalsupport import GoalCase
from umwayi import gapfeed, goalloop, goalrun as gr, goalstate as gs, needsyou, taskqueue

H = 3600
SHADOW = "# Goal\n\n## Current module\n`Shadow mode`\n"
CAP = (("cause", {"word": "worktree_cap"}),)


class Ctx:
    def __init__(self, root, now, when):
        self.root, self.now, self.when, self.said = root, now, when, []

    def say(self, line):
        self.said.append(line)


class ShadowDeadlineTests(GoalCase):
    def park(self, shadow, **kw):
        if shadow:
            (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        goal = self.approved(**kw)
        self.move(goal, "T-01", "needs owner", "ask")
        a = gs.read_task(self.root, goal, "T-01")["approval"]
        return goal, a["deadline"] - a["asked"]

    def test_a_shadow_ask_is_due_in_two_hours(self):
        self.assertEqual(gs.SHADOW_WAIT_HOURS, 2)
        self.assertEqual(self.park(True)[1], 2 * H)

    def test_without_shadow_the_ask_stays_24_hours(self):
        self.assertEqual(self.park(False)[1], 24 * H)

    def test_a_shorter_wait_hours_of_the_goal_is_kept_in_shadow(self):
        self.assertEqual(self.park(True, wait_hours=1)[1], 1 * H)

    def test_the_loop_says_one_fixed_line_when_the_shadow_ask_passes_its_deadline(self):
        goal, _ = self.park(True)
        self.clock.advance(2 * H + 5)
        ctx, st = Ctx(self.root, self.clock(), self.when), goalloop._State()
        goalloop._hand_to_panel(ctx, st)
        goalloop._hand_to_panel(ctx, st)
        self.assertEqual(len(ctx.said), 1)
        self.assertIn("waited 2 h for an answer (shadow mode, no user)", ctx.said[0])
        self.assertIn("goes to the panel", ctx.said[0])
        self.clock.advance(gs.PANEL_GRACE_S)
        for r in taskqueue.open_tasks(self.root):
            taskqueue.close(self.root, r.id, self.when, reason="test: no panel work")
        self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock()), [])  # Q-1437 (on purpose): the first expiry renews once
        self.clock.advance(2 * 3600 + gs.PANEL_GRACE_S)
        self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock()), [])  # G-0706b (NEW-A-08): the panel decides, the timer denies nothing
        from unittest import mock
        with mock.patch("umwayi.needsyou.owner_cause", lambda root, goal, task, reason, shadow=False: "money"):  # a wait of the owner's alone still ends in a denial
            self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock()), [(goal, "T-01")])


class WorktreeCapTests(GoalCase):
    def capped(self):
        (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        goal = self.approved()
        self.move(goal, "T-01", "needs owner", "leftover", facts=CAP)
        return goal

    def test_the_cap_is_not_a_shadow_gap_cause(self):
        self.assertNotIn("worktree_cap", gapfeed.SHADOW_CAUSES)
        self.assertLessEqual(set(gapfeed.SHADOW_CAUSES), set(needsyou.SHADOW_ROUTED))

    def test_a_capped_task_files_no_gap_row(self):
        goal = self.capped()
        self.assertTrue(gapfeed.cap_held(self.root, goal, "T-01"))
        self.assertIsNone(gapfeed.feed(self.root, goal, "T-01", "leftover", CAP, self.when))
        self.assertIsNone(gapfeed.feed(self.root, goal, "T-01", "leftover", (), self.when))  # the panel's own feed names no cause
        self.assertEqual([r for r in taskqueue.open_tasks(self.root) if r.kind == "task"], [])

    def test_the_loop_queues_it_again_once_a_tree_is_free(self):
        goal = self.capped()
        ctx, st = Ctx(self.root, self.clock(), self.when), goalloop._State()
        with mock.patch.object(gr, "free_worktrees", return_value=[(goal, "T-02")]) as free, mock.patch.object(gr, "worktrees_full", return_value=False):
            goalloop._requeue_capped(ctx, st)
        free.assert_called_once()
        self.assertEqual(self.state(goal, "T-01"), "queued")
        self.assertEqual(len(ctx.said), 1)
        self.assertIn("waited for a free worktree (worktree_cap, shadow mode)", ctx.said[0])
        self.assertEqual(needsyou.recheck_count(self.root, goal, "T-01", "worktree_cap"), 1)

    def test_the_task_waits_while_the_cap_is_still_met(self):
        goal = self.capped()
        ctx, st = Ctx(self.root, self.clock(), self.when), goalloop._State()
        with mock.patch.object(gr, "free_worktrees", return_value=[]), mock.patch.object(gr, "worktrees_full", return_value=True):
            goalloop._requeue_capped(ctx, st)
        self.assertEqual(self.state(goal, "T-01"), "needs owner")
        self.assertEqual(ctx.said, [])

    def test_the_retries_are_bounded(self):
        goal = self.capped()
        for _ in range(needsyou.MAX_RECHECKS):
            needsyou.bump(self.root, goal, "T-01", "worktree_cap")
        ctx, st = Ctx(self.root, self.clock(), self.when), goalloop._State()
        with mock.patch.object(gr, "free_worktrees", return_value=[]), mock.patch.object(gr, "worktrees_full", return_value=False):
            goalloop._requeue_capped(ctx, st)
        self.assertEqual(self.state(goal, "T-01"), "stopped")  # G-0703c (Q-1435): the used retries end by a named panel answer, not a wait for a person
        self.assertIn("The panel answered no", ctx.said[0])

    def test_outside_shadow_mode_nothing_is_retried(self):
        goal = self.capped()
        (self.root / "main-goal.md").write_text("# Goal\n", encoding="utf-8")
        ctx, st = Ctx(self.root, self.clock(), self.when), goalloop._State()
        with mock.patch.object(gr, "free_worktrees", return_value=[]), mock.patch.object(gr, "worktrees_full", return_value=False):
            goalloop._requeue_capped(ctx, st)
        self.assertEqual(self.state(goal, "T-01"), "needs owner")
