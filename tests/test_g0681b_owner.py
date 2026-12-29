"""G-0681b: shadow mode has no user, so no routable wait is a line for the owner (e2e33)."""
import types
import unittest
from unittest import mock

from deploy import container, driver, panelstep
from tests.goal import cmdsupport as cs
from umwayi import gapfeed, goal as gl, goalloop, goalrun as gr, goalstate as gs, needsyou


class OwnerCauseTests(unittest.TestCase):
    def cause(self, cause):
        return mock.patch.object(needsyou.gs, "view", return_value={"G-1": types.SimpleNamespace(tasks={"T-01": types.SimpleNamespace(cause=cause)})})

    def test_routed_causes_are_the_panels_in_shadow_mode_only(self):
        for c in needsyou.SHADOW_ROUTED:
            with self.cause(c):
                self.assertIsNone(needsyou.owner_cause("r", "G-1", "T-01", "config", shadow=True), c)
        with self.cause("helper_denied"):
            self.assertEqual(needsyou.owner_cause("r", "G-1", "T-01", "config"), "helper_denied")  # outside shadow mode it is as before

    def test_real_owner_decisions_stay_the_owners_in_shadow_mode(self):
        for c in ("budget_said_ask", "broker_lost", "guard_file_changed", "unchecked_tool_call", "provenance_not_recorded"):
            with self.cause(c):
                self.assertEqual(needsyou.owner_cause("r", "G-1", "T-01", "unclear", shadow=True), c)

    def test_a_closed_pull_request_is_the_panels_in_shadow_mode_only(self):  # N-40
        with self.cause("pull_request_closed"):
            self.assertIsNone(needsyou.owner_cause("r", "G-1", "T-01", "pr_closed", shadow=True))
            self.assertEqual(needsyou.owner_cause("r", "G-1", "T-01", "pr_closed"), "pull_request_closed")

    def test_worktree_cap_text_does_not_say_a_person_chooses(self):
        row = needsyou.TABLE["worktree_cap"]
        self.assertEqual(row[0], needsyou.PANEL)
        self.assertNotIn("owner chooses", " ".join(row))

    def test_gapfeed_shadow_causes_are_routed(self):
        self.assertLessEqual(set(gapfeed.SHADOW_CAUSES), set(needsyou.SHADOW_ROUTED))


class LoopTests(unittest.TestCase):
    def ctx(self):
        return types.SimpleNamespace(root="r", said=[], say=lambda *a: None, now=0)

    def test_a_routed_wait_is_not_on_the_owner_list_in_shadow_mode(self):
        with mock.patch.object(goalloop.gl, "_shadow_run", return_value=True), mock.patch.object(needsyou, "owner_cause", return_value=None):
            self.assertTrue(goalloop._shadow_panel(self.ctx(), "G-1", "T-01", "leftover"))
        with mock.patch.object(goalloop.gl, "_shadow_run", return_value=False), mock.patch.object(needsyou, "owner_cause", return_value=None):
            self.assertFalse(goalloop._shadow_panel(self.ctx(), "G-1", "T-01", "leftover"))
        with mock.patch.object(goalloop.gl, "_shadow_run", return_value=True), mock.patch.object(needsyou, "owner_cause", return_value="budget_said_ask"):
            self.assertFalse(goalloop._shadow_panel(self.ctx(), "G-1", "T-01", "ask"))

    def test_the_short_list_is_one_line(self):
        items = [f"goal G-M{n:04d} task T-01 needs you (leftover): umwayi goal answer G-M{n:04d} T-01 yes|no" for n in range(15)]
        text = goalloop._short_items(items)
        self.assertNotIn("\n", text)
        self.assertNotIn("umwayi goal answer", text)
        self.assertIn("G-M0000 T-01 (leftover)", text)
        self.assertTrue(text.endswith("and 3 more"))

    def test_the_handled_line_names_no_command(self):
        self.assertNotIn("umwayi goal", goalloop.SHADOW_GAP_WORDS)


class PanelTests(unittest.TestCase):
    def test_left_line_has_no_owner_in_shadow_mode(self):
        with mock.patch.object(panelstep.panelbackup, "shadow_on", return_value=True):
            line = panelstep.left_line("r", "G-1", "T-01", "leftover", "owner_cause")
        self.assertNotIn("owner", line.replace("owner_cause", ""))
        with mock.patch.object(panelstep.panelbackup, "shadow_on", return_value=False):
            self.assertIn("is left to the owner", panelstep.left_line("r", "G-1", "T-01", "leftover", "x"))

    def test_config_wait_goes_to_a_gap_row(self):
        fed = []
        with mock.patch.object(gapfeed, "shadow_cause", return_value=True), \
                mock.patch.object(panelstep.gs if hasattr(panelstep, "gs") else needsyou.gs, "view",
                                  return_value={"G-1": types.SimpleNamespace(tasks={"T-01": types.SimpleNamespace(cause="helper_denied")})}), \
                mock.patch("umwayi.goal.handled_gap", side_effect=[None, ("Q-1", 1, 6)]), \
                mock.patch.object(gapfeed, "feed", side_effect=lambda *a: fed.append(a)), \
                mock.patch.object(panelstep.shadow, "log_today", return_value="d"):
            got = panelstep._shadow_cause_gap("r", "G-1", "T-01", "config", None, print)
        self.assertEqual(got[0], "handed")
        self.assertEqual(fed[0][3:5], ("config", (("cause", {"word": "helper_denied"}),)))


class LoginTests(unittest.TestCase):
    def test_login_line_is_a_fixed_cause_in_shadow_mode(self):
        project = types.SimpleNamespace(root="r")
        with mock.patch("umwayi.panelbackup.shadow_on", return_value=True):
            for name in ("muse", "bedrock"):
                text = container.signin_repair(project, name)
                self.assertNotIn("muse login", text)
                self.assertNotIn("aws configure", text)
        with mock.patch("umwayi.panelbackup.shadow_on", return_value=False):
            self.assertIn("aws configure", container.signin_repair(project, "bedrock"))


class SigninGapTests(unittest.TestCase):
    def run_gap(self, shadow, missing, now, since, closed=False):
        import json
        import tempfile
        from pathlib import Path
        from umwayi import taskqueue
        said, added = [], []
        with tempfile.TemporaryDirectory() as d:
            if since is not None:
                Path(d, ".umwayi").mkdir()
                Path(d, container.SIGNIN_SINCE_FILE).write_text(json.dumps(since))
            fake = types.SimpleNamespace(id="Q-1")
            with mock.patch("umwayi.panelbackup.shadow_on", return_value=shadow), \
                    mock.patch.object(gapfeed, "closed_gap", return_value=closed), mock.patch.object(gapfeed, "is_full", return_value=False), \
                    mock.patch.object(taskqueue, "add_row", side_effect=lambda *a: (added.append(a), (fake, True))[1]), \
                    mock.patch("deploy.shadow.log_today", return_value="2026-12-25"):
                got = container.signin_gap(types.SimpleNamespace(), d, missing, now, said.append)
            kept = json.loads(Path(d, container.SIGNIN_SINCE_FILE).read_text()) if Path(d, container.SIGNIN_SINCE_FILE).is_file() else None
        return got, said, added, kept

    def test_a_gap_row_after_24_hours_only(self):
        got, said, added, kept = self.run_gap(True, {"muse"}, 1000, None)
        self.assertEqual((got, added, kept["since"]), ([], [], {"muse": 1000}))  # first sight: the time starts
        got, said, added, kept = self.run_gap(True, {"muse"}, 1000 + container.SIGNIN_GAP_S, {"since": {"muse": 1000}})
        self.assertEqual(got, ["Q-1"])
        self.assertEqual(len(added), 1)
        self.assertIn("helper muse", added[0][2])
        self.assertIn("(reason config)", said[0])

    def test_signed_in_loses_its_time_and_no_row_outside_shadow_mode(self):
        got, _said, added, kept = self.run_gap(True, set(), 5, {"since": {"muse": 1}})
        self.assertEqual((got, added, kept), ([], [], {"since": {}, "queued": {}}))
        got, _said, added, _kept = self.run_gap(False, {"muse"}, 10 ** 9, {"since": {"muse": 1}})
        self.assertEqual((got, added), ([], []))


    def test_a_closed_row_is_queued_again_after_seven_days(self):
        t0 = 10 ** 6
        state = {"since": {"muse": 1}, "queued": {"muse": t0}}
        got, _said, added, _kept = self.run_gap(True, {"muse"}, t0 + container.SIGNIN_AGAIN_S - 1, state, closed=True)  # fake clock: one second early
        self.assertEqual((got, added), ([], []))
        got, said, added, kept = self.run_gap(True, {"muse"}, t0 + container.SIGNIN_AGAIN_S, state, closed=True)
        self.assertEqual(got, ["Q-1"])
        self.assertEqual(kept["queued"], {"muse": t0 + container.SIGNIN_AGAIN_S})
        self.assertIn("helper muse", said[0])


class PlanStartTests(cs.CmdCase):
    def start_with_no_start(self, shadow):
        with mock.patch.object(gl, "_shadow_run", return_value=shadow), \
                mock.patch.object(gl.gr, "run_plan", return_value=gr.Outcome(3, "", "ask", "worktree_cap")):
            self.call("start", cs.GOAL_TEXT, "claude-guide", 20)
        return "\n".join(self.err + getattr(self, "out", []))

    def test_shadow_mode_does_not_say_ask_me_first_for_a_plan_that_did_not_start(self):
        text = self.start_with_no_start(True)
        self.assertIn("the next plan pass tries again", text)
        self.assertNotIn("Ask me first", text)

    def test_outside_shadow_mode_the_plan_that_did_not_start_still_asks(self):
        text = self.start_with_no_start(False)
        self.assertIn("Ask me first", text)
        self.assertIn("did not start (worktree_cap)", text)
        self.assertNotIn("next plan pass tries again", text)

    def test_the_line_function_says_the_next_plan_pass_tries_again_in_shadow_mode(self):
        # G-0684d: the function that makes the line, called directly (the two tests above run the real start)
        with mock.patch.object(gl, "_shadow_run", return_value=True):
            line = gl.plan_not_started_line(types.SimpleNamespace(), "G-1", "worktree_cap")
        self.assertIn("the next plan pass tries again", line)
        self.assertNotIn("Ask me first", line)


class AnswerTextTests(cs.CmdCase):
    """L7-04, N7-B2, RB-29: the text of a yes in shadow mode, and that the answered task is startable by the loop's next pass."""

    def answer_yes(self, shadow, reason="unclear"):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", reason, when=self.when, now=self.clock())
        with mock.patch.object(gl, "_shadow_run", return_value=shadow):
            self.assertEqual(self.call("answer", goal, "T-01", "yes"), 0, self.err)
        return goal, "\n".join(self.out)

    def test_shadow_mode_says_the_loop_starts_it_and_names_no_command(self):
        goal, out = self.answer_yes(True)
        out = out[out.index("Goal %s task T-01 is queued again" % goal):]  # what the answer said, not the set up lines
        self.assertIn("is queued again (shadow mode, no user): the loop starts it by itself.", out)
        for old in ("Answering starts nothing", "umwayi goal run", "git worktree remove", "git branch -d"):
            self.assertNotIn(old, out)
        # RB-29: the answer queued the task, so the loop's next pass (same slice) starts it; no command of a person is between.
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "queued")
        self.assertEqual(gr.next_queued(self.root, goal), "T-01")

    def test_outside_shadow_mode_the_text_is_as_it_was(self):
        _goal, out = self.answer_yes(False)
        self.assertIn("Answering starts nothing", out)
        self.assertNotIn("shadow mode", out)

    def test_an_answered_line_is_never_followed_by_an_owner_line(self):
        """RB-04: `answered by the panel. Nothing is asked of you` and `Waiting for you` for the same task cannot both be said in shadow mode."""
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "ask", when=self.when, now=self.clock())
        t = gs.read_task(self.root, goal, "T-01")
        ctx = types.SimpleNamespace(root=self.root, now=0.0, when=self.when)
        with mock.patch.object(gl, "_shadow_run", return_value=True), mock.patch.object(needsyou, "owner_cause", return_value=None), \
                mock.patch.object(goalloop, "_split_waiting", return_value=([], [])):
            said = gl._needs_you_lines(ctx, goal, t, "x")
            gate = goalloop._gate_all(ctx)[0]
            owner = goalloop.waiting_for_owner(ctx)
            handled = goalloop.handled_lines(ctx)
        self.assertIn("is answered by the panel. Nothing is asked of you.", said[0])
        self.assertFalse([line for line in gate if "Waiting for you" in line or "umwayi goal answer" in line])
        self.assertFalse([line for line in owner if "umwayi goal answer" in line])
        self.assertTrue([line for line in handled if goal in line])  # the task is on the handled list instead (its gap row, or the fixed phrase)

    def test_an_accepted_fix_cap_vote_stays_off_the_owner_list(self):
        """RB-24: a fix_cap wait the panel accepted (its gap row not yet written) was back on the owner list; in shadow mode it is the panel's."""
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock())
        ctx = types.SimpleNamespace(root=self.root, now=0.0, when=self.when)
        with mock.patch.object(gl, "_shadow_run", return_value=True), mock.patch.object(needsyou, "owner_cause", return_value=None), \
                mock.patch.object(goalloop, "_split_waiting", return_value=([], [])):
            self.assertFalse([x for x in goalloop.waiting_for_owner(ctx) if goal in x])
            self.assertTrue([x for x in goalloop.handled_lines(ctx) if goal in x])
        with mock.patch.object(gl, "_shadow_run", return_value=True), mock.patch.object(needsyou, "owner_cause", return_value="budget_said_ask"), \
                mock.patch.object(goalloop, "_split_waiting", return_value=([], [])):
            self.assertTrue([x for x in goalloop.waiting_for_owner(ctx) if goal in x])  # an owner only cause stays on the list


class RetryTailTests(unittest.TestCase):
    """RC-16: the kept worktree line says the retry waits for its gap row in shadow mode, for the owner elsewhere."""

    def test_retry_tail(self):
        d = driver.Driver.__new__(driver.Driver)
        d.root = "r"
        with mock.patch("umwayi.panelbackup.shadow_on", return_value=True):
            self.assertEqual(d._retry_tail(), "The retry waits for its gap row (shadow mode, no user).")
        with mock.patch("umwayi.panelbackup.shadow_on", return_value=False):
            self.assertEqual(d._retry_tail(), "The retry waits for the owner.")


class LaneLineTests(unittest.TestCase):
    """L7-09, N7-B5: the cap limits new plans, not goals that already run; the number before `of at most` never passes the cap."""

    def line(self, ready):
        ctx = types.SimpleNamespace(root="r")
        with mock.patch.object(goalloop, "_owner_waiting_count", return_value=0), mock.patch.object(goalloop, "_ready_total", return_value=ready), \
                mock.patch.object(goalloop, "_max_ready_plans", return_value=3), mock.patch.object(goalloop.gl, "_main_module", return_value=None), \
                mock.patch.object(goalloop.gl, "_shadow_run", return_value=True), mock.patch.object(goalloop, "_file_stuck", return_value={}):
            return goalloop._lane_line(ctx, "nothing", ["the drain"])

    def test_four_runnable_goals_print_three_of_three_and_the_rest_apart(self):
        line = self.line(4)
        self.assertNotIn("4 of at most 3", line)
        self.assertIn("3 of at most 3 ready (+1 already runnable, over the cap, no new plan is made)", line)

    def test_under_the_cap_the_line_is_as_it_was(self):
        self.assertIn("2 of at most 3 ready;", self.line(2))


class StaleTextTests(unittest.TestCase):
    """ST-1: no text of the table says a helper is benched for the day, or that the owner chooses which worktree to remove."""

    def test_no_stale_words_in_the_table_the_owner_reads(self):
        for cause, row in needsyou.TABLE.items():
            text = " ".join(str(x) for x in row)
            self.assertNotIn("benched for the day", text, cause)
            self.assertNotIn("owner chooses which to remove", text, cause)
        self.assertIn("benched for 4 hours", " ".join(needsyou.TABLE["helper_denied"]))
        self.assertEqual(gr.HARD_FAULT_S, 4 * 3600)  # the 4 hours the text names is the figure the bench really uses


if __name__ == "__main__":
    unittest.main()
