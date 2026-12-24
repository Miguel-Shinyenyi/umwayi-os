"""G-0132 T-01: `goal loop` starts the next queued task when at most one finished task waits to be published, and none
when two or more wait.

The fakes are those of test_goal_loop and test_goal_loop_all. A finished task is a task in review; it waits to be
published while it has no draft pull request.
"""

import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal import test_goal_loop_all as ta
from umwayi import goalci, goalloop, goalpr
from umwayi import goalstate as gs
from umwayi.errors import UmwayiError


class WaitingCase(ta.AllCase):
    def setUp(self):
        super().setUp()
        self.open_prs = [7]  # a pull request is open, so no finished task can be published
        self.goals_made = 0

    def g_start(self, tasks=1, size=40, folder="umwayi"):
        # G-0564: each goal plans its own files, so the cross goal guard (umwayi/goalfiles.py) lets goals start side by side
        # here, as these tests pin the waiting limits and not the files. test_g0564_cross_goal pins the files.
        self.goals_made += 1
        folder = f"umwayi/area{self.goals_made}"
        (self.root / folder).mkdir(parents=True, exist_ok=True)
        (self.root / folder / "notes.md").write_text("notes\n", encoding="utf-8")
        rs.git(self.root, "add", folder)
        rs.git(self.root, "commit", "-q", "-m", f"area {self.goals_made}")
        return super().g_start(tasks, size, folder)

    def held_lines(self):
        return [line for line in self.out if "wait to be published" in line]


class OneGoalTests(WaitingCase):
    def test_with_one_waiting_task_and_an_open_pull_request_the_next_queued_task_starts(self):
        goal = self.g_ready(2)
        self.to_review(goal, "T-01")
        self.assertEqual(self.loop(goal, passes=1), 0, self.err)
        self.assertEqual(self.published, [])
        self.assertEqual(self.started, [(goal, "T-02")])
        self.assertEqual(self.states(goal), ["in review", "in review"])
        self.assertEqual(self.held_lines(), [])

    def test_with_two_waiting_tasks_no_third_task_starts_and_a_line_says_why(self):
        goal = self.g_ready(3)
        self.to_review(goal, "T-01")
        self.to_review(goal, "T-02")
        self.assertEqual(self.loop(goal, passes=1), 0, self.err)
        self.assertEqual(self.started, [])
        self.assertEqual(self.states(goal), ["in review", "in review", "queued"])
        self.assertEqual(self.held_lines(), [
            f"Loop: 2 finished tasks wait to be published (goal {goal} task T-01, goal {goal} task T-02). "
            "No new task starts while two or more wait."])

    def test_the_loop_fills_up_to_two_waiting_tasks_then_waits(self):
        goal = self.g_ready(3)
        self.assertEqual(self.loop(goal, passes=4), 0, self.err)
        self.assertEqual(self.started, [(goal, "T-01"), (goal, "T-02")])
        self.assertEqual(self.naps, 1)  # pass 3 held and waited, pass 4 was the last
        self.assertEqual(len(self.held_lines()), 1)  # said once, not every pass

    def test_a_merge_of_one_of_two_waiting_tasks_lets_the_next_task_start(self):
        goal = self.g_ready(3)
        self.to_review(goal, "T-01")
        self.to_review(goal, "T-02")
        self.on_nap = lambda n: self.merge_next.append((goal, "T-01"))
        self.assertEqual(self.loop(goal, passes=2), 0, self.err)
        self.assertEqual(self.started, [(goal, "T-03")])


class AllGoalsTests(WaitingCase):
    def test_all_starts_a_task_of_another_goal_when_one_finished_task_waits(self):
        first, second = self.g_ready(1), self.g_ready(1)
        self.to_review(first, "T-01")
        self.assertEqual(self.loop_all(passes=1), 0, self.err)
        self.assertEqual(self.started, [(second, "T-01")])

    def test_all_starts_a_task_of_a_third_goal_when_two_goals_each_have_one_finished_task(self):
        # the owner, 2026-12-13: the limit of two is for one goal (its tasks are stacked); another goal starts from main
        first, second, third = self.g_ready(1), self.g_ready(1), self.g_ready(1)
        self.to_review(first, "T-01")
        self.to_review(second, "T-01")
        self.assertEqual(self.loop_all(passes=1), 0, self.err)
        self.assertEqual(self.started, [(third, "T-01")])
        self.assertEqual(self.held_lines(), [])

    def test_all_passes_a_goal_with_two_finished_tasks_and_starts_another_goal(self):
        first, second = self.g_ready(3), self.g_ready(1)
        self.to_review(first, "T-01")
        self.to_review(first, "T-02")
        self.assertEqual(self.loop_all(passes=1), 0, self.err)
        self.assertEqual(self.started, [(second, "T-01")])
        self.assertEqual(self.states(first), ["in review", "in review", "queued"])
        self.assertEqual(self.held_lines(), [
            f"Loop: 2 finished tasks wait to be published (goal {first} task T-01, goal {first} task T-02). "
            "No new task of that goal starts; another goal goes on."])

    def test_all_starts_nothing_when_only_the_full_goal_has_a_queued_task(self):
        first = self.g_ready(3)
        self.to_review(first, "T-01")
        self.to_review(first, "T-02")
        self.assertEqual(self.loop_all(passes=1), 0, self.err)
        self.assertEqual(self.started, [])
        self.assertIn("No new task starts while two or more wait.", "\n".join(self.held_lines()))

    def test_all_starts_nothing_past_the_limit_of_all_goals_together(self):
        goals = [self.g_ready(1) for _ in range(goalloop.MAX_WAITING_ALL + 2)]
        for g in goals[:-1]:
            self.to_review(g, "T-01")
        self.assertEqual(self.loop_all(passes=1), 0, self.err)
        self.assertEqual(self.started, [])
        self.assertEqual(self.states(goals[-1]), ["queued"])
        self.assertEqual(len(self.held_lines()), 1)


class HolderTests(WaitingCase):
    """The owner, 2026-12-13 (G-0179 T-02): the task whose pull request is open was answered and went back to `queued`.
    Two finished tasks waited for its pull request, the start gate held it because two tasks waited, and nothing moved.
    The holder of what others wait for runs first, and it is worked on by a fix try on its branch."""

    def holder(self, n=3):
        goal = self.g_ready(n)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "needs owner", "unclear", branch=f"umwayi/{goal.lower()}-t-01", tip="b" * 40)
        self.move(goal, "T-01", "queued", "answered")
        self.published.append((goal, "T-01"))
        return goal

    def run_all(self, passes=1):
        fixed = []
        with mock.patch.object(goalloop.gl, "fix_run", lambda ctx, g, t: fixed.append((g, t))):
            self.assertEqual(self.loop_all(passes=passes), 0, self.err)
        return fixed

    def test_the_task_that_holds_the_open_pull_request_gets_a_fix_try_although_two_finished_tasks_wait(self):
        goal = self.holder()
        self.to_review(goal, "T-02")
        self.to_review(goal, "T-03")
        self.assertEqual(self.run_all(), [(goal, "T-01")])
        self.assertEqual(self.started, [])  # it is not built from the start: its branch holds its work
        self.assertIn("starts by itself, on the task's own branch, before anything that waits for it.", self.text())

    def test_the_holder_is_never_built_from_the_start_and_another_goal_goes_on(self):
        goal, other = self.holder(1), self.g_ready(1)
        self.assertEqual(self.run_all(passes=2), [(goal, "T-01")])  # the fix try is the work of the first pass
        self.assertEqual(self.started, [(other, "T-01")])

    def test_an_answered_task_with_no_pull_request_is_built_as_before(self):
        goal = self.holder(1)
        self.published.clear()
        self.assertEqual(self.run_all(), [])
        self.assertEqual(self.started, [(goal, "T-01")])

    def test_the_fix_command_takes_an_answered_task_with_work_and_refuses_any_other_queued_task(self):
        goal, plain = self.holder(1), self.g_ready(1)
        ctx = self.ctx([])
        self.assertEqual(goalloop.gl._fix_needs_failed(ctx, goal, "T-01")["state"], "queued")
        with self.assertRaises(goalloop.gl.Refused):
            goalloop.gl._fix_needs_failed(ctx, plain, "T-01")

    def test_the_fix_try_of_a_holder_is_asked_for_once_for_each_count_of_tries(self):
        goal = self.holder(1)
        self.assertEqual(self.run_all(passes=3), [(goal, "T-01")])


class BusyRetryTests(WaitingCase):
    """Scan 7 (Q-0373): a busy run lock made the loop's fix retry final for the whole loop run. A busy lock clears by
    itself, so the try is asked for again after a wait that doubles (systemd Restart with a growing RestartSec)."""

    def failed(self):
        goal = self.g_ready(1)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "tests")
        return goal

    def test_a_fix_retry_that_met_a_busy_lock_is_asked_for_again_and_one_that_was_refused_is_not(self):
        goal = self.failed()
        asked = []

        def busy_twice(ctx, g, t):
            asked.append(st_pass())
            if len(asked) < 3:
                raise goalloop.gl.AskFirst("Another goal run holds the run lock. No fix try was started.")

        passes = []
        real_begin = goalloop._State.begin

        def begin(state):
            real_begin(state)
            passes.append(state.passes)

        def st_pass():
            return passes[-1]

        with mock.patch.object(goalloop.gl, "fix_run", busy_twice), mock.patch.object(goalloop._State, "begin", begin):
            self.loop_all(passes=10)
        self.assertEqual(asked, [1, 3, 7])  # 2 passes after the first, 4 after the second
        self.assertIn("It is asked for again after a wait.", self.text())

        asked.clear()
        passes.clear()

        def refused(ctx, g, t):
            asked.append(st_pass())
            raise goalloop.gl.Refused("No fix try was started.")

        other = self.failed()
        with mock.patch.object(goalloop.gl, "fix_run", refused), mock.patch.object(goalloop._State, "begin", begin):
            self.loop_all(passes=6)
        self.assertEqual(len([a for a in asked]), 2)  # each failed task once: a refusal is final in this loop run
        self.assertTrue(other)

    def test_a_busy_lock_is_not_asked_about_for_ever(self):
        goal = self.failed()
        asked = []

        def busy(ctx, g, t):
            asked.append(1)
            raise goalloop.gl.AskFirst("busy")

        with mock.patch.object(goalloop.gl, "fix_run", busy), mock.patch.object(goalloop, "RETRY_BUSY_MAX", 2):
            self.loop_all(passes=40)
        self.assertEqual(len(asked), 3, goal)  # the first ask and two more


class OverBudgetTests(WaitingCase):
    """Scan 2 (Q-0368): a task that would pass its budget was skipped with one line. It still counted as work that waits,
    so no plan was made, and the owner's list did not name it."""

    def test_a_goal_whose_next_task_would_pass_its_budget_counts_no_queued_task_and_is_in_the_owners_list(self):
        goal, other = self.g_ready(2), self.g_ready(2)
        ctx = self.ctx([])
        self.assertEqual(goalloop._queued_count(ctx), 4)
        self.assertIsNone(goalloop._over_budget(ctx, goal))
        with mock.patch.object(goalloop.gr, "budget_block", lambda root, g, t: "goal" if g == goal else None):
            self.assertEqual(goalloop._over_budget(ctx, goal), ("T-01", "goal"))
            self.assertEqual(goalloop._queued_count(ctx), 2)
            lines = goalloop.waiting_for_owner(ctx)
        self.assertIn(f"goal {goal} task T-01 cannot start, it would pass its goal budget, and nothing more of goal {goal} "
                      f"starts: umwayi goal status {goal}", lines)
        self.assertFalse(any(other in line for line in lines))


class StaleMainTests(WaitingCase):
    """Scan 3 and 5 (Q-0369, Q-0371): main could not be updated because a run held the lock, and it was behind origin.
    The start was then refused as stale and the task needed the owner. It stays queued and the next pass looks again."""

    def test_no_task_starts_on_a_main_that_is_behind_and_could_not_be_updated_and_it_starts_once_it_could(self):
        from umwayi import goalsync
        goal = self.g_ready(1)
        behind = [True]
        busy = goalsync.Taken(False, "main was not updated: a goal run is going.", busy=True)

        def take(root):
            return busy if behind[0] else goalsync.Taken(False, "main was not updated: it already holds every commit.", True)

        with mock.patch.object(goalsync, "take_main", take), mock.patch.object(goalloop, "_main_is_behind", lambda ctx: behind[0]):
            self.assertEqual(self.loop_all(passes=2), 0, self.err)
            self.assertEqual((self.started, self.states(goal)), ([], ["queued"]))
            self.assertIn("does not start in this pass. It stays queued.", self.text())
            behind[0] = False
            self.assertEqual(self.loop_all(passes=1), 0, self.err)
        self.assertEqual(self.started, [(goal, "T-01")])

    def test_a_root_with_a_changed_file_is_not_waited_for_since_it_does_not_clear_by_itself(self):
        from umwayi import goalsync
        goal = self.g_ready(1)
        dirty = goalsync.Taken(False, "main was not updated: the root has a changed or untracked file.")
        with mock.patch.object(goalsync, "take_main", lambda root: dirty), mock.patch.object(goalloop, "_main_is_behind", lambda ctx: True):
            self.assertEqual(self.loop_all(passes=1), 0, self.err)
        self.assertEqual(self.started, [(goal, "T-01")])

    def test_a_main_that_could_not_be_updated_but_is_not_behind_holds_nothing_back(self):
        from umwayi import goalsync
        goal = self.g_ready(1)
        busy = goalsync.Taken(False, "main was not updated: a goal run is going.", busy=True)
        with mock.patch.object(goalsync, "take_main", lambda root: busy), mock.patch.object(goalloop, "_main_is_behind", lambda ctx: False):
            self.assertEqual(self.loop_all(passes=1), 0, self.err)
        self.assertEqual(self.started, [(goal, "T-01")])


class BrokenPullRequestTests(WaitingCase):
    """Scan 1 (Q-0383): one broken pull request held back every new task of every goal, also after the loop had given
    up repairing it. As a merge queue: the failing entry is taken out of the way and the rest goes on."""

    def broken(self, goal):
        return mock.patch.object(goalci, "start_block_of", lambda ctx: (goal, 7, "h" * 40, "has a failed CI run on its head"))

    def test_under_loop_all_only_the_goal_of_the_broken_pull_request_is_held_and_another_goal_starts(self):
        first, second = self.g_ready(2), self.g_ready(1)
        self.to_review(first, "T-01")
        with self.broken(first):
            self.assertEqual(self.loop_all(passes=1), 0, self.err)
        self.assertEqual(self.started, [(second, "T-01")])
        self.assertEqual(self.states(first), ["in review", "queued"])
        self.assertIn(f"so no new task of goal {first} starts until that is repaired. The other goals go on.", self.text())

    def test_a_loop_of_one_goal_is_held_as_before(self):
        first = self.g_ready(2)
        self.to_review(first, "T-01")
        with self.broken(first):
            self.assertEqual(self.loop(first, passes=1), 0, self.err)
        self.assertEqual(self.started, [])
        self.assertIn("so no new task starts until that is repaired.", self.text())

    def test_start_block_gives_the_same_answer_without_the_goal(self):
        with self.broken("G-0001"):
            self.assertEqual(goalci.start_block(None), (7, "h" * 40, "has a failed CI run on its head"))
        with mock.patch.object(goalci, "start_block_of", lambda ctx: None):
            self.assertIsNone(goalci.start_block(None))


class PublishOrderTests(ta.AllCase):
    """Scan 8 (Q-0374): the first ready task by id was tried in every pass, and every other waited behind it."""

    def tried(self, passes, fails=()):
        seen = []

        def publish(ctx, goal, only=None):
            seen.append((goal, only))
            if (goal, only) not in fails:
                self.published.append((goal, only))
                self.open_prs = [len(self.published)]

        self.fake_publish = publish  # the fixture's stand-in for `goal.auto_publish`
        self.assertEqual(self.loop_all(passes=passes), 0, self.err)
        return seen

    def test_the_goal_whose_task_entered_review_first_is_published_first(self):
        first, second = self.g_ready(1), self.g_ready(1)
        self.to_review(second, "T-01")
        self.to_review(first, "T-01")
        self.assertEqual(self.tried(1), [(second, "T-01")])

    def test_a_task_that_cannot_be_published_waits_and_the_next_goal_has_its_turn(self):
        first, second = self.g_ready(1), self.g_ready(1)
        self.to_review(first, "T-01")
        self.to_review(second, "T-01")
        seen = self.tried(2, fails={(first, "T-01")})
        self.assertEqual(seen, [(first, "T-01"), (second, "T-01")])

    def test_a_task_that_keeps_failing_is_tried_after_waits_that_double(self):
        first = self.g_ready(1)
        self.to_review(first, "T-01")
        seen = self.tried(8, fails={(first, "T-01")})
        self.assertEqual(len(seen), 3)  # passes 1, 3 and 7

    def test_within_a_goal_the_first_task_goes_first(self):
        goal = self.g_ready(2)
        self.to_review(goal, "T-01")
        self.to_review(goal, "T-02")
        self.assertEqual(self.tried(1), [(goal, "T-01")])


class SoonWaitTests(unittest.TestCase):
    """Scan 9 (Q-0375): after a busy lock the loops waited the same 60 seconds and met again."""

    def test_the_wait_after_a_busy_lock_is_short_differs_by_process_and_is_never_longer_than_the_usual_wait(self):
        waits = {goalloop.soon_wait(60, pid) for pid in range(100, 130)}
        self.assertEqual((min(waits), max(waits)), (goalloop.SOON_S, goalloop.SOON_S + goalloop.SOON_SPREAD - 1))
        self.assertGreater(len(waits), 3)
        self.assertEqual(goalloop.soon_wait(1, 105), 1)
        self.assertEqual(goalloop.soon_wait(0, 105), 1)

    def test_a_pass_starts_with_the_usual_wait(self):
        st = goalloop._State()
        st.soon = True
        st.begin()
        self.assertFalse(st.soon)


class PublishedSetTests(WaitingCase):
    """Scan 10 (Q-0376): `_unpublished` asked the logbook once for each task in review. One checked read answers all."""

    def test_one_read_gives_the_same_answer_as_the_ask_for_each_task(self):
        from umwayi import goalpr, logbook
        first, second = self.g_ready(2), self.g_ready(1)
        ctx = self.ctx([])
        self.assertEqual(goalloop.gl._published_set(ctx), set())
        self.assertTrue(goalpr.record_found(self.root, first, "T-02", 7, when=self.when))
        reads, real = [], logbook.read_checked

        def counted(root):
            reads.append(1)
            return real(root)

        with mock.patch.object(logbook, "read_checked", counted):
            known = goalloop.gl._published_set(ctx)
        self.assertEqual((known, len(reads)), ({(first, "T-02")}, 1))
        for g, t in ((first, "T-01"), (first, "T-02"), (second, "T-01")):
            self.assertEqual(goalloop.gl._published(ctx, g, t), (g, t) in known, (g, t))

    def test_a_logbook_that_cannot_be_read_is_none(self):
        from umwayi import logbook
        with mock.patch.object(logbook, "read_checked", mock.Mock(side_effect=UmwayiError("broken"))):
            self.assertIsNone(goalloop.gl._published_set(self.ctx([])))


class UnreadableViewTests(WaitingCase):
    def test_a_logbook_view_that_cannot_be_read_at_the_start_gate_starts_no_task(self):
        goal = self.g_ready(2)
        real_view, broken = gs.view, []

        def view(root):
            if broken:
                raise UmwayiError("the logbook cannot be read")
            return real_view(root)

        def last_step_before_the_gate(*a, **kw):
            broken.append(True)  # every earlier step of the pass read the view
            return False

        with mock.patch.object(gs, "view", view), mock.patch.object(goalci, "step", last_step_before_the_gate):
            self.assertEqual(self.loop(goal, passes=1), 0, self.err)
        self.assertTrue(broken)
        self.assertEqual(self.started, [])
        self.assertEqual(self.states(goal), ["queued", "queued"])
        self.assertIn("Loop: the logbook view cannot be read (LOGBOOK.md or LOGBOOK.record: check it with umwayi logbook verify), so no task starts.", self.out)  # it names the files (review point on pull request 359)
        self.assertNotIn("starts next", self.text())


class OwnerGateTests(WaitingCase):
    def test_with_one_waiting_task_a_task_that_needs_the_owner_halts_only_its_own_goal_under_all(self):
        # the owner, 2026-12-13: under `loop all` the other goals go on; a loop of one goal still waits, as before
        first, second, third = self.g_ready(2), self.g_ready(1), self.g_ready(1)
        self.to_review(first, "T-01")
        self.move(second, "T-01", "needs owner", "unclear")
        self.assertEqual(self.loop(first, passes=2), 0, self.err)
        self.assertEqual(self.started, [])
        self.assertEqual(self.states(first), ["in review", "queued"])
        self.assertIn(f"Waiting for you: goal {second} task T-01 needs you (unclear). Nothing more starts until you answer.",
                      self.text())
        self.assertEqual(self.loop(goalloop.ALL, passes=1), 0, self.err)
        self.assertEqual(self.started, [(first, "T-02")])  # one task waits to be published, so one more may start
        self.assertEqual(self.states(second), ["needs owner"])
        self.assertIn(f"Nothing more of goal {second} starts until you answer; the other goals go on.", self.text())



class OpenLimitTests(ta.AllCase):
    """Q-0355 (the owner, 2026-12-13): with `open_pull_requests` above 1 a ready task of another goal is published
    while a pull request is open; one pull request for a goal."""

    def publish_with(self, limit, heads, passes=1):
        seen = []

        def publish(ctx, goal, only=None):
            seen.append((goal, only))

        self.fake_publish = publish
        self.open_prs = [n for n, _h in heads]
        with mock.patch.object(goalpr, "open_limit", lambda root: limit), \
                mock.patch.object(goalpr, "open_heads", lambda repo: list(heads)):
            self.assertEqual(self.loop_all(passes=passes), 0, self.err)
        return seen

    def test_with_the_limit_of_one_an_open_pull_request_holds_every_ready_task_as_before(self):
        first = self.g_ready(1)
        self.to_review(first, "T-01")
        self.assertEqual(self.publish_with(1, [(7, "umwayi/g-0099-t-01")]), [])

    def test_with_two_a_ready_task_of_another_goal_is_published_beside_the_open_one(self):
        first = self.g_ready(1)
        self.to_review(first, "T-01")
        self.assertEqual(self.publish_with(2, [(7, "umwayi/g-0099-t-01")]), [(first, "T-01")])

    def test_a_ready_task_of_the_goal_that_has_the_open_pull_request_waits_and_another_goal_goes(self):
        first, second = self.g_ready(1), self.g_ready(1)
        self.to_review(first, "T-01")
        self.to_review(second, "T-01")
        head = f"umwayi/{first.lower()}-t-09"
        self.assertEqual(self.publish_with(2, [(7, head)]), [(second, "T-01")])
        self.assertEqual(self.publish_with(2, [(7, head), (9, f"umwayi/{second.lower()}-t-09")]), [])

    def test_a_full_count_holds_every_ready_task(self):
        first = self.g_ready(1)
        self.to_review(first, "T-01")
        self.assertEqual(self.publish_with(2, [(7, "umwayi/g-0098-t-01"), (9, "umwayi/g-0099-t-01")]), [])

    def test_an_open_pull_request_whose_head_names_no_goal_holds_every_ready_task(self):
        first = self.g_ready(1)
        self.to_review(first, "T-01")
        self.assertEqual(self.publish_with(2, [(7, None)]), [])


if __name__ == "__main__":
    unittest.main()
