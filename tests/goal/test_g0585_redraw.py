"""G-0585 (Modal run e2e22): a tester run refused for a sign in (or a payment, or a start that never happened) is a role re-draw from the
agents that are ready, not a failed fix try; a switched off CLI is skipped in every draw, with one `Draw: NAME skipped` line; the slice
prints one `Sign-in check` line per checked CLI. Fakes only; the clock is the test's own."""
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_limit_swap import SwapCase
from umwayi import clienable, goalfix as gf, goalrun as gr, roleseats


def refused(word):
    return {"steps": [{"print": "Agent x: " + word}, {"exit": 1}], "spend": 1}


class TesterRedrawTests(SwapCase):
    def good(self):
        return [{"steps": rs.builder_steps(), "spend": 5}, {"steps": rs.tester_steps(), "spend": 4}, {"steps": rs.check_steps(), "spend": 3}]

    def run_refused(self, word):
        goal = self.approved(1)
        b, _t, c = self.good()
        out = self.run_task(goal, "T-01", [b, refused(word), {"steps": rs.tester_steps(), "spend": 4}, c])
        return goal, out

    def test_a_tester_refused_for_sign_in_is_redrawn_and_no_try_is_counted(self):
        goal, out = self.run_refused("not signed in, run login")
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        started = self.agents_started()
        self.assertNotEqual(started[2], started[1])  # a second tester took the role
        self.assertEqual(gf.try_results(self.events(goal)), [])  # not a failed fix try
        self.assertTrue(any(l.startswith("Role re-draw:") and "No try is counted" in l for l in self.out), self.out)
        self.assertFalse(any(l.startswith("Limit swap:") for l in self.out), self.out)
        self.assertIn(started[1], roleseats.not_ready(self.root, now=int(self.clock()) + 5, home=None))  # the refused tester is marked

    def test_a_payment_refusal_is_redrawn_too(self):
        goal, out = self.run_refused("payment required, add a payment method")
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        self.assertEqual(gf.try_results(self.events(goal)), [])

    def test_the_mark_ends_with_the_clock_so_the_agent_is_drawn_again_later(self):
        self.run_refused("not signed in, run login")
        name = self.agents_started()[1]
        t = int(self.clock())
        self.assertIn(name, roleseats.not_ready(self.root, now=t + 60, home=None))
        self.assertNotIn(name, roleseats.not_ready(self.root, now=t + 3 * 86400, home=None))


class BuilderRedrawTests(SwapCase):
    """G-0597 (guide review G-0387 point 1): the REAL path for a builder: a builder run refused for a sign in cause is re-drawn to another
    ready agent, no try is counted, and at most REDRAW_TRIES re-draws are made."""

    def good(self):
        return [{"steps": rs.builder_steps(), "spend": 5}, {"steps": rs.tester_steps(), "spend": 4}, {"steps": rs.check_steps(), "spend": 3}]

    def test_a_builder_refused_for_sign_in_is_redrawn_and_no_try_is_counted(self):
        goal = self.approved(1)
        g = self.good()
        out = self.run_task(goal, "T-01", [refused("not signed in, run login"), g[0], g[1], g[2]])
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        started = self.agents_started()
        self.assertNotEqual(started[1], started[0])  # a second builder took the role
        self.assertEqual(gf.try_results(self.events(goal)), [])
        self.assertTrue(any(l.startswith("Role re-draw:") and "builder helper" in l and "No try is counted" in l for l in self.out), self.out)
        self.assertIn(started[0], roleseats.not_ready(self.root, now=int(self.clock()) + 5, home=None))

    def test_at_most_three_re_draws_are_made_for_one_builder_start(self):
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", [refused("not signed in, run login")] * 6)
        redraws = [l for l in self.out if l.startswith("Role re-draw:")]
        self.assertLessEqual(len(redraws), gr.REDRAW_TRIES, self.out)
        self.assertNotEqual(out.exit, 0)


class OffCliTests(unittest.TestCase):
    def test_the_skip_line_names_a_switched_off_cli_once(self):
        rows = [SimpleNamespace(name="u-muse-build", platform="muse", provider=None), SimpleNamespace(name="u-codex-build", platform="codex", provider=None)]
        env = {clienable.env_name("muse"): "0"}
        with mock.patch("umwayi.agents.load", return_value=rows):
            lines = roleseats.skip_lines("/x", ["u-muse-build", "u-codex-build"], now=1, environ=env)
        # G-0686d (R1-08): the line says who switched the CLI off
        self.assertEqual(lines, ["Draw: u-muse-build skipped: the CLI is switched off (by the owner's switch UMWAYI_CLI_MUSE=0)"])

    def pick(self, off, goal_builder="a-build"):
        mk = lambda n, p: SimpleNamespace(name=n, platform=p, writes=True)  # noqa: E731
        rows = [mk("a-build", "claude-code"), mk("b-build", "muse"), mk("c-build", "opencode")]
        said = []
        stub = SimpleNamespace(root="/x", goal="G-0001", env=SimpleNamespace(now=lambda: 2_000_000), read_fix_events=lambda: [], say=said.append,
                               g={"builder": goal_builder, "tester": "t", "guide": "g"})
        with mock.patch.object(gr.agents, "load", return_value=rows), mock.patch.object(gr.agents, "canonical", side_effect=lambda _a, n: n), \
                mock.patch.object(gr, "_known_builder_names", return_value=["a-build", "b-build", "c-build"]), \
                mock.patch.object(gr, "_goal_judge_names", return_value=[]), \
                mock.patch.object(roleseats, "cooling", return_value={"a-build"}), mock.patch.object(roleseats, "out_today", return_value=set()), \
                mock.patch.object(roleseats, "switched_off", return_value=off):
            return gr._FixRun._pick_rotated_builder(stub), said

    def test_the_fix_try_rotation_skips_a_switched_off_cli(self):
        got, said = self.pick({"b-build"})
        self.assertEqual(got, "c-build")  # b-build (muse) is next in file order but its CLI is off
        self.assertEqual(said, ["Draw: b-build skipped: the CLI is switched off (by the owner's switch)"])  # G-0686d (R1-08)

    def test_without_the_switch_the_next_builder_is_taken(self):
        self.assertEqual(self.pick(set())[0], "b-build")


if __name__ == "__main__":
    unittest.main()
