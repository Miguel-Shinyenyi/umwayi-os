"""G-0698c (guide row G-0399, asks 2, 3, 5 and 6): what ends a stuck task in open budget mode, and the parallel vote pass at a usage limit.

Ask 2: one stuck task (builder, tester and fix tries all spend the per run cap, the panel renews it again and again) is driven for real
(real supervisor, real git, a fake clock, fake helper runs); the booked UU stays under the Bedrock credit stop and the day cap and the chain ends
by a named cause (`fix_cap`, after `needsyou.MAX_RECHECKS` renewals).
Ask 3: the numbers come from the code and the live units.yaml; the counted fix tries are NOT given again by a panel renewal; the Bedrock stop ends a
Bedrock chain before the paper figure; the day cap does NOT end a chain in open mode (the owner's G-0593), and nothing but the slice end does for
other helpers. Ask 5 is in `tests/test_g0698c_vote_limit.py`.
"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import driver, rootstate
from tests import test_deploy_driver as base
from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, T1
from umwayi import bedrockgate, budget, credits, goalfix as gf, goalrun as gr, goalstate as gs, needsyou, taskuu, units

OPEN_UNITS = ("version: 1\nlimits:\n  per_run: 600\n  per_day: 24000\n  per_agent_per_day: 14400\n  per_platform_per_day: 19200\n  mode: open\n")
CREDITS = credits.parse("version: 1\ncredits:\n  bedrock:\n    total_uu: 12000\n    read: 2026-12-23\n")
DAY = "2026-12-26"
BIG = min(taskuu.SIZE_FALLBACK_UU["9+"], taskuu.CEILING_UU)  # the 9+ file task of the budget worst case line: 500 UU
RUN_UU = 600  # every run books the per run cap: the worst case
SELF = Path.home() / "workspace" / "umwayi-self"


def ledger_of(platform, runs, agent="u-x"):
    """A fake ledger: `runs` settled runs of RUN_UU each, on `platform`, reserved on the day of the credit reading."""
    reserves = {f"{i:016x}": SimpleNamespace(date="2026-12-23", platform=platform, agent=agent, micros=RUN_UU * units.MICROS_PER_UU, provider="")
                for i in range(runs)}
    settles = {r: SimpleNamespace(micros=RUN_UU * units.MICROS_PER_UU) for r in reserves}
    return SimpleNamespace(reserves=reserves, settles=settles)


class NumbersFromTheCode(unittest.TestCase):
    def limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "units.yaml").write_text(OPEN_UNITS, encoding="utf-8")
            return units.load(Path(tmp), DAY).limits

    def test_the_paper_bound_and_the_two_stops_in_uu(self):
        lim = self.limits()
        paper = budget.task_worst_case_uu(BIG, lim["per_run"], needsyou.MAX_RECHECKS, True, None, gf.MAX_TRIES)
        self.assertEqual((BIG, lim["per_run"], needsyou.MAX_RECHECKS, gf.MAX_TRIES), (500, 600, 5, 3))
        self.assertEqual(paper, 26376)  # 6594 x 4: (499 + 600) x 6 allowances x (1 + 3 fix tries)
        self.assertEqual(lim["per_day"], 24000)
        left_at_stop = 12000 * bedrockgate.STOP_PERCENT // 100
        self.assertEqual(left_at_stop, 600)
        self.assertEqual(12000 - left_at_stop, 11400)  # the Bedrock stop: spent 11400 UU of the US$120 credit

    def test_the_live_units_file_holds_the_same_limits(self):
        if not (SELF / "units.yaml").is_file():
            self.skipTest("the live umwayi-self folder is not on this machine")
        live = units.load(SELF, DAY).limits  # read only
        self.assertEqual((live["per_run"], live["per_day"]), (600, 24000))
        self.assertEqual(credits.read(SELF)["bedrock"].total_uu, 12000)

    def test_the_bedrock_stop_ends_a_bedrock_chain_before_the_paper_bound_and_the_day_cap(self):
        n = 0
        while bedrockgate.check(CREDITS, ledger_of("bedrock", n), DAY) is None:
            n += 1
        self.assertEqual(n, 19)  # 19 runs of 600 UU = 11400 UU
        self.assertEqual(bedrockgate.check(CREDITS, ledger_of("bedrock", n), DAY),
                         "Bedrock: stop, 5 percent of the credits is left (left 600 UU of 12000)")  # the named cause
        self.assertLess(n * RUN_UU, 24000)
        self.assertLess(n * RUN_UU, 26376)

    def test_a_chain_of_other_helpers_is_never_ended_by_the_bedrock_stop(self):
        runs = 26376 // RUN_UU + 1  # the paper bound, in runs of the per run cap
        self.assertIsNone(bedrockgate.check(CREDITS, ledger_of("claude-code", runs), DAY))
        self.assertIsNone(bedrockgate.check(CREDITS, ledger_of("opencode", runs), DAY))  # opencode with no Bedrock provider row

    def test_the_stop_line_is_the_one_the_driver_slice_line_names(self):
        self.assertIn("5 percent", bedrockgate.stop_line(600, 12000))


class DayCapInOpenMode(base.Case):
    """G-0593 (owner): open mode lifts the day cap. So the day cap (24000 UU) does NOT end a chain; the only end the slice has is `slice_end`."""

    def over(self, spent, mode):
        d = self.driver()
        d.sleep = lambda s: None
        with mock.patch.object(rootstate, "spent_today_uu", return_value=spent), mock.patch.object(budget, "open_mode_read", return_value=mode), \
                mock.patch.object(driver.Driver, "cap_meter", return_value={"metered": spent}):
            return d, d.over_cap()

    def test_the_day_cap_does_not_end_a_chain_in_open_mode_but_does_in_capped_mode(self):
        paper = 26376
        cap = base.PROJECT.daily_cap_uu
        d, closed = self.over(paper, True)
        self.assertFalse(closed, "open mode: the paper bound is over the cap and nothing closes")
        d, closed = self.over(paper, False)
        self.assertTrue(closed)
        self.assertEqual(d.cap_why, "spend over cap")  # capped mode: the named cause
        self.assertGreater(paper, cap)


class StuckTaskChain(FixCase):
    """One task whose builder changes nothing and whose tester fails, renewed by the panel until the renewals are used."""

    def spend_uu(self):
        return budget.day_totals(budget.read_ledger(self.root), self.env.when()[:10]).used // rs.U

    def renew(self, goal):
        """The panel's yes (a renewal): the task is queued again and the automatic answer is counted, as `panelstep` does."""
        gs.answer_approval(self.root, goal, T1, "yes", when=self.when, now=self.clock(), panel=True)
        self.assertEqual(needsyou.bump(self.root, goal, T1, "fix_cap"), needsyou.recheck_count(self.root, goal, T1, "fix_cap"))

    def drive(self):
        (self.root / "units.yaml").write_text(OPEN_UNITS, encoding="utf-8")
        goal = self.approved(n=1)
        first = self.run_task(goal, T1, [{"steps": rs.builder_steps(), "spend": RUN_UU}, {"steps": rs.tester_steps(("fail",)), "spend": RUN_UU}])
        self.assertEqual((first.state, first.reason), ("failed", "tests"))
        trace = []
        for _ in range(needsyou.MAX_RECHECKS + 2):
            for _try in range(gf.MAX_TRIES + gr.NO_CHANGE_FREE + gr.SATISFIED_FREE + 2):  # fix tries until the cap says needs owner
                self.make_env([{"steps": [{"exit": 0}], "spend": RUN_UU}])
                out = gr.run_fix_try(self.env, goal, T1)
                if out.exit == 3:
                    break
            trace.append((out.word, self.record(goal)["state"], self.record(goal)["reason"], self.spend_uu()))
            if self.record(goal)["state"] != "needs owner" or not needsyou.recheck_left(self.root, goal, T1, "fix_cap"):
                break  # a renewed task whose rebuild failed stays `failed` with the cap reached: the loop files its gap row (`goalloop._feed_failed`), no second yes
            self.renew(goal)
            self.run_task(goal, T1, [{"steps": rs.builder_steps(), "spend": RUN_UU}, {"steps": rs.tester_steps(("fail",)), "spend": RUN_UU}])
            self.clock.advance(60)  # fake time passes between the panel's looks
        return goal, trace

    def test_a_panel_renewal_does_not_give_the_counted_fix_tries_again(self):
        goal = self.failed_task()
        for _ in range(gf.MAX_TRIES + gr.NO_CHANGE_FREE + 1):
            self.make_env([{"steps": [{"exit": 0}], "spend": 1}])
            if gr.run_fix_try(self.env, goal, T1).exit == 3:
                break
        self.assertEqual(self.record(goal)["reason"], "fix_cap")
        before = gf.failed_tries(self.events(goal))
        self.renew(goal)
        self.run_task(goal, T1, [{"steps": rs.builder_steps(), "spend": 1}, {"steps": rs.tester_steps(("fail",)), "spend": 1}])
        self.make_env([{"steps": [{"exit": 0}], "spend": 1}])
        out = gr.run_fix_try(self.env, goal, T1)
        self.assertEqual((out.exit, out.word), (3, "fix_cap"))
        self.assertEqual(self.children.started(), 0, "no builder starts: the three counted tries stay used after the yes")
        self.assertEqual(gf.failed_tries(self.events(goal)), before)

    def test_the_full_chain_ends_by_a_named_cause_under_the_credit_stop_and_the_day_cap(self):
        goal, trace = self.drive()
        self.assertEqual([t[:3] for t in trace], [("fix_cap", "needs owner", "fix_cap"), ("fix_cap", "failed", "tests")])
        word, state, reason, booked = trace[-1]
        # the named end: the cap word `fix_cap` refuses the next try, and the capped failed task is a gap row, not a second yes
        self.assertGreaterEqual(gf.failed_tries(self.events(goal)), gf.MAX_TRIES)
        self.assertEqual(needsyou.recheck_count(self.root, goal, T1, "fix_cap"), 1)  # one renewal was used of MAX_RECHECKS
        self.assertTrue(needsyou.recheck_left(self.root, goal, T1, "fix_cap"))
        self.assertLess(booked, 11400, "under the Bedrock credit stop (US$120 less 5 percent)")
        self.assertLess(booked, 24000, "under the day cap")
        self.assertLess(booked, 26376, "under the paper bound")
        self.assertEqual(booked, 10 * RUN_UU)  # first build 2 runs, 3 free no change + 3 counted tries = 6 runs (4800 in all), the rebuild 2 runs (1200)

if __name__ == "__main__":
    unittest.main()
