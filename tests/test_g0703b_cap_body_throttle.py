"""G-0703b (Q-1434, Q-1443, Q-1444; owner 2026-12-26: nothing may limit umwayi-os from working in shadow mode). Real git in a planted root, fake helpers
as child processes. Each test fails on the code before: the cap handed the task to `needs owner`, a refused body ended as `no_commit` with the builder
out for 4 h, and a throttled Bedrock route benched every model."""
import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_usage_pause import PauseCase
from tests.test_g0681a_jam import JamCase
from umwayi import goalfix as gf, goalgit as gg, goalrun as gr, goalstate as gs, logbook, roleseats, usagepause

SHADOW = "# Goal\n\n## Current module\n`Shadow mode`\n"
OVER = "Bedrock proxy: the body is over the outer limit of 4 MiB (5202302 bytes, limit 4194304)"
OLD = "Bedrock proxy: the body is missing or too big"
THROTTLE = "An error occurred (ThrottlingException) when calling the Converse operation: Too many requests, please wait before trying again."


class CapParkTests(JamCase):
    def capped(self, shadow):
        if shadow:
            (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        old = self.idle()
        (self.wt(old) / "left.txt").write_text("work\n", encoding="utf-8")
        goal = self.approved(1)
        scripts = [{"steps": rs.builder_steps(goal, "T-01"), "spend": 3}, {"steps": rs.tester_steps()}, {"steps": rs.check_steps()}]
        with mock.patch.object(gg, "MAX_WORKTREES", 1), gs.task_lock(self.root, old, "T-01"):  # the one tree is being worked on: nothing can be given back
            out = self.run_task(goal, "T-01", scripts)
        return goal, out

    def test_outside_shadow_mode_the_old_hand_off_stays(self):
        goal, out = self.capped(False)
        self.assertEqual((out.state, out.word), ("needs owner", "worktree_cap"), out)
        self.assertEqual(self.task_state(goal), ("needs owner", "leftover"))

    def test_in_shadow_mode_the_task_is_parked_queued_and_never_needs_owner(self):
        goal, out = self.capped(True)
        self.assertEqual((out.exit, out.state, out.word), (0, "queued", "worktree_cap_wait"), out)
        self.assertEqual(self.task_state(goal)[0], "queued")
        said = "\n".join(self.out)
        self.assertIn("stays queued and starts again in the next slice", said)
        self.assertNotIn("needs owner", said)
        self.assertNotIn("asked of you", said.replace("Nothing is asked of anyone", ""))  # the old shadow sentence is gone
        self.assertEqual(sum("eight task worktrees exist" in x for x in self.out), 1)

    def test_a_task_that_was_running_goes_back_to_queued(self):
        (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        goal = self.approved(1)
        run = gr._Run(self.env if self.env else self.make_env([]) or self.env, goal, "T-01")
        gs.change_state(self.root, goal, "T-01", "running", "start", when=self.when, now=self.clock())
        with self.assertRaises(gr._Done) as d:
            run.park_for_cap()
        self.assertEqual((d.exception.outcome.state, d.exception.outcome.word), ("queued", "worktree_cap_wait"))
        self.assertEqual(self.task_state(goal), ("queued", "resumed"))


class ProxyBodyTests(rs.RunCase):
    def run_builder(self, steps, spend=1):
        (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        goal = self.approved(1)
        with mock.patch.object(roleseats, "mark_out") as out, mock.patch.object(roleseats, "mark_not_ready") as ready, \
                mock.patch.object(roleseats, "mark_body_refused", return_value=True) as body:
            res = self.run_task(goal, "T-01", [{"steps": steps, "spend": spend}])
        self.limit_marks = out
        return goal, res, body, ready

    def only_the_short_swap(self, body):
        """G-0713e (E39-25): the swap happened (the builder mark is written for at least one agent) and it is the short one of `goalrun.PROXY_SWAP_S`, no 4 h bench."""
        self.assertTrue(body.call_args_list, "the agent is put out of the builder draw")
        self.assertEqual(self.limit_marks.call_args_list, [], "G-0713e: a refused body is no usage limit, so the limit mark is never written")
        for call in body.call_args_list:
            self.assertEqual(call.kwargs["until"] - call.kwargs["now"], gr.PROXY_SWAP_S, call)

    def test_an_exit_zero_with_the_over_limit_line_ends_proxy_body_and_is_not_benched(self):
        goal, res, out, _ = self.run_builder([{"print": "working"}, {"print": OVER}, {"exit": 0}])
        self.assertEqual(res.word, "proxy_body", res)
        self.only_the_short_swap(out)
        said = "\n".join(self.out)
        self.assertIn("5202302 bytes", said)  # the line stays in the cause text
        self.assertNotIn("made no change at all", said)
        self.assertNotIn("no_commit", said.replace("not counted as no_commit", ""))

    def test_the_old_one_line_text_is_the_same_cause_even_with_exit_two(self):
        goal, res, out, ready = self.run_builder([{"print": OLD}, {"exit": 2}])
        self.assertEqual(res.word, "proxy_body", res)
        self.only_the_short_swap(out)
        ready.assert_not_called()  # no readiness mark, so not a network or other class bench

    def test_a_later_proxy_line_that_is_no_refusal_is_not_the_cause(self):
        _, res, _, _ = self.run_builder([{"print": OVER}, {"print": "Bedrock proxy: call 3 answered 200"}, {"exit": 0}])
        self.assertEqual(res.word, "no_commit", res)

    def test_no_proxy_line_stays_a_no_commit(self):
        _, res, _, _ = self.run_builder([{"print": "nothing to do"}, {"exit": 0}])
        self.assertEqual(res.word, "no_commit", res)


class RoutePauseTests(PauseCase):
    def setUp(self):
        super().setUp()
        # both module globals are reset: the shared route deadline, and the repair time limit that `route_pause` reads through `_time_up()`
        # (a limit left set by another test of the same process would end the wait early with `repair_time`)
        for p in (mock.patch.dict(gr._ROUTE_PAUSE, {"until": 0}), mock.patch.object(gr, "_LIMIT_END", None), mock.patch.object(roleseats, "bedrock_names", return_value=frozenset({"claude-build"}))):
            p.start()
            self.addCleanup(p.stop)
        (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")

    def limited(self):
        return {"steps": [{"print": THROTTLE}, {"exit": 1}], "spend": 1}

    def test_a_429_after_the_proxy_retries_pauses_the_route_once_and_counts_no_try(self):
        goal = self.approved(1)
        with mock.patch.object(roleseats, "mark_not_ready") as ready:
            out = self.run_task(goal, "T-01", [self.limited()] + self.good_scripts())
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        pauses = self.pauses()
        self.assertEqual(len(pauses), 1)
        self.assertIn("role bedrock route", pauses[0])
        self.assertEqual(sum(x.startswith("Bedrock route paused") for x in self.out), 1, self.out)
        ready.assert_not_called()  # no model is benched
        self.assertEqual(gf.try_results(self.events(goal)), [])

    def test_a_second_throttle_inside_the_pause_waits_without_a_second_line(self):
        goal = self.approved(1)
        gr._ROUTE_PAUSE["until"] = int(self.clock()) + 600  # another task already paused the route (a wide margin: the clock runs on in a slow CI)
        out = self.run_task(goal, "T-01", [self.limited()] + self.good_scripts())
        self.assertEqual(out.exit, 0, self.out)
        self.assertEqual(self.pauses(), [])
        self.assertFalse(any(x.startswith("Bedrock route paused") for x in self.out))

    def test_outside_shadow_mode_or_off_bedrock_nothing_changes(self):
        goal = self.approved(1)
        with mock.patch.object(roleseats, "bedrock_names", return_value=frozenset()):
            self.run_task(goal, "T-01", [self.limited()])
        self.assertEqual(self.pauses(), [])


if __name__ == "__main__":
    unittest.main()
