"""G-0536 (Modal run e2e17: `Panel answers not taken: G-M0024 T-01 already_voted, G-M0055 T-01 builder_not_seated`).
(1) A task whose builder is of a helper with no seat on the panel (codex, vibe) was skipped as `builder_not_seated`; nobody needs to sit
out for such a builder, so the panel now votes. (2) A `fix_cap` wait with no next builder says in one line how many candidates each rule
left out. (3) A vote row with a silent judge (no verdict) is no vote: the answer is asked again, at most MAX_SILENT_RETRIES times."""
import dataclasses
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, panelstep, rootstate, shadow
from tests import test_deploy_driver as base
from umwayi import goalstate as gs, needsyou, panel

GOAL, TASK = "G-0007", "T-01"
PLAT = {"a": "claude-code", "b": "opencode", "c": "copilot", "x-codex": "codex", "x-unknown": None}


class Wired(base.Case):
    def setUp(self):
        super().setUp()
        self.d = self.driver(dataclasses.replace(base.PROJECT, panel=("a", "b", "c")))
        self.home.mkdir(parents=True, exist_ok=True)
        self.builder = "x-codex"
        state = rootstate.RootState(False, 0, (), {(GOAL, TASK): "needs owner"}, (), {})
        for p in (mock.patch.object(rootstate, "read", return_value=state),
                  mock.patch.object(gs, "builder_of", lambda root, goal, task: self.builder),
                  mock.patch.object(shadow, "platforms_of", lambda root, names: [PLAT.get(n) for n in names]),
                  mock.patch.object(shadow, "settle", lambda root, file: 0),
                  mock.patch.object(self.d, "panel_ok", return_value=True),
                  mock.patch.object(self.d, "recheck_due", return_value=False)):
            p.start()
            self.addCleanup(p.stop)
        self.asked = []
        self.file = self.home / driver.SHADOW_FILE

    def answer(self, *a, **kw):
        self.asked.append(a[1:3])
        return "owner"

    def run_answers(self):
        self.d.vote_waiting(answer=self.answer, phase="answers")
        return getattr(self.d, "_answer_skips", [])

    def silent_row(self, match=None):
        roles = panel.Roles("x-codex", ("a", "b"))
        row = panel.vote_row("answer", GOAL, TASK, panel.OWNER, match, roles=roles, first=None, second=None)
        shadow.append_row(self.file, row)
        return row


class SeatTests(Wired):
    def test_a_builder_of_a_helper_with_no_panel_seat_is_voted_on(self):
        self.assertEqual(self.run_answers(), [])
        self.assertEqual(self.asked, [(GOAL, TASK)])

    def test_a_builder_that_agents_yaml_does_not_know_is_still_skipped_with_a_fixed_word(self):
        self.builder = "x-unknown"
        self.assertEqual(self.run_answers(), [f"{GOAL} {TASK} builder_unknown"])
        self.assertEqual(self.asked, [])

    def test_a_task_with_no_builder_is_skipped(self):
        self.builder = None
        self.assertEqual(self.run_answers(), [f"{GOAL} {TASK} builder_unknown"])

    def test_the_judges_drawn_for_a_codex_builder_are_two_panel_members(self):
        roles = shadow.judges_for("x-codex", ["a", "b", "c"], "ab" * 8, "answer G T", root=self.home)
        self.assertEqual(len(set(roles.judges)), 2)
        self.assertNotIn("x-codex", roles.judges)


class SilentVoteTests(Wired):
    def setUp(self):
        super().setUp()
        self.d.p = dataclasses.replace(self.d.p, panel_approves=True)

    def test_a_silent_unsettled_row_is_asked_again_and_a_real_one_is_not(self):
        self.silent_row()
        self.assertEqual(self.run_answers(), [])
        self.assertEqual(self.asked, [(GOAL, TASK)])

    def test_after_the_cap_of_silent_rows_it_is_already_voted(self):
        for _ in range(driver.MAX_SILENT_RETRIES):
            self.silent_row()
        self.assertEqual(self.run_answers(), [f"{GOAL} {TASK} already_voted"])
        self.assertEqual(self.asked, [])

    def test_a_vote_with_two_verdicts_that_waits_for_the_owner_stays_voted(self):
        v = panel.Verdict("accept", ("ok",), "x") if hasattr(panel, "Verdict") else None
        roles = panel.Roles("x-codex", ("a", "b"))
        shadow.append_row(self.file, panel.vote_row("answer", GOAL, TASK, panel.OWNER, None, roles=roles, first=v, second=v))
        self.assertEqual(self.run_answers(), [f"{GOAL} {TASK} already_voted"])
        self.assertEqual(self.asked, [])

    def test_without_the_panel_acting_a_silent_row_is_not_asked_again(self):
        self.d.p = dataclasses.replace(self.d.p, panel_approves=False)
        self.silent_row()
        self.assertEqual(self.run_answers(), [f"{GOAL} {TASK} already_voted"])


class NoBuilderLineTests(unittest.TestCase):
    def test_the_line_counts_each_rule_once(self):
        plats = {"old": "opencode", "same": "opencode", "off": "codex", "lim": "droid", "nodata": "vibe", "guide": "copilot", "ok": "cursor"}
        names = list(plats)
        with mock.patch.object(needsyou, "_platforms", lambda root: plats), \
                mock.patch.object(needsyou.clienable, "agent_is_on", lambda platform, environ=None, provider=None: platform != "codex"), \
                mock.patch.object(needsyou.roleseats, "pool", lambda root, kind, listed, environ=None: tuple(n for n in listed if n != "lim")), \
                mock.patch.object(needsyou.roleseats, "out_today", lambda root: set()), \
                mock.patch("umwayi.datarule.reads_user_text", lambda root, name, today=None: name not in ("nodata", "ok")), \
                mock.patch.object(needsyou.gs, "read_goal", lambda root, goal: {"guide": "guide"}), \
                mock.patch.object(needsyou.gs, "read_task", lambda root, goal, task: {}), \
                mock.patch.object(needsyou.gs, "task_roles", lambda g, t: {"builder": "old", "tester": "t"}), \
                mock.patch.object(needsyou.probecount, "not_working", lambda root, cli, route: False):
            # G-0710c: no other helper is ready, so the sibling agent of the failed helper takes the work (the short case, by agent)
            self.assertEqual(needsyou.next_builder("r", "G-1", "T-01", names), "same")
            self.assertIsNone(needsyou.no_builder_line("r", "G-1", "T-01", names))
            with mock.patch("umwayi.datarule.reads_user_text", lambda root, name, today=None: name not in ("nodata", "ok", "same")):
                self.assertIsNone(needsyou.next_builder("r", "G-1", "T-01", names))
                self.assertEqual(needsyou.no_builder_line("r", "G-1", "T-01", names),
                                 "Needs you: goal G-1 task T-01 fix_cap has no next builder, candidates 7: out at limit 1, benched 1, "
                                 "wrong data rule 3, same as guide or tester 1, same helper as the failed one 0.")
            plats["other"] = "kimi"
            with mock.patch.object(needsyou.roleseats, "pool", lambda root, kind, listed, environ=None: tuple(n for n in listed if n != "lim") + ("other",)):
                self.assertEqual(needsyou.next_builder("r", "G-1", "T-01", names + ["other"]), "other")  # another helper first; the sibling waits

    def test_no_line_when_a_builder_is_found(self):
        plats = {"old": "opencode", "new": "droid"}
        with mock.patch.object(needsyou, "_platforms", lambda root: plats), \
                mock.patch.object(needsyou.clienable, "agent_is_on", lambda platform, environ=None, provider=None: True), \
                mock.patch("umwayi.datarule.reads_user_text", lambda root, name, today=None: True), \
                mock.patch.object(needsyou.roleseats, "out_today", lambda root: set()), \
                mock.patch.object(needsyou.probecount, "not_working", lambda root, cli, route: False), \
                mock.patch.object(needsyou.gs, "read_goal", lambda root, goal: {"guide": "g"}), \
                mock.patch.object(needsyou.gs, "read_task", lambda root, goal, task: {}), \
                mock.patch.object(needsyou.gs, "task_roles", lambda g, t: {"builder": "old", "tester": "t"}), \
                mock.patch.object(needsyou.rolerotation, "last_helpers", lambda root: {}):
            self.assertEqual(needsyou.next_builder("/nonexistent-g0536", "G-1", "T-01", ["old", "new"]), "new")
            self.assertIsNone(needsyou.no_builder_line("/nonexistent-g0536", "G-1", "T-01", ["old", "new"]))


if __name__ == "__main__":
    unittest.main()
