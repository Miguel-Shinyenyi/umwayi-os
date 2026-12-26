"""G-0706b (e2e37, L2): six panel faults, each with a fixture that fails on the old code. Fakes only: a planted root, fake judges, no network.

E37-12  a review pass where every judge is silent gave no verdict: one silence line per ask, a fresh vote per queue row, and a silent seat
        is replaced again and again from the same roster until two judges answer.
Q-1488  plans and answers that the panel kept (`shadow.deferred`) are asked first in the next slice (the old ordering test only ever saw the
        oldest row first, so it could not fail).
E37-23  a fix cap chain that has ended gets its `Chain end` answer although every gap slot is held.
NEW-A-06  an amendment vote uses the same roster fallback and keeps a vote that no seat could finish; the failure line carries the full cause.
NEW-A-08  in shadow mode the ask timer renews the ask and never denies one that the panel may decide.
E37-22  the plan count cap does not skip a plan in shadow mode."""
import dataclasses
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import amendlane, amendvote, driver, judgelimit, judgelog, judgeslice, panelstep, rootstate, shadow
from tests import test_deploy_driver as base
from tests.goal.goalsupport import GoalCase
from umwayi import amend, gapfeed, goalstate as gs, needsyou, panel, queuedecide, taskqueue

SHADOW_GOAL = "# Main goal\n\n## Current module\n\nShadow mode\n"
WHEN = "2026-12-26"
BUILDER = "u-builder-claude"
GUIDE, VIBE, CODEX, DROID, COPILOT = "u-guide-claude", "u-vibe", "u-codex", "u-droid", "u-copilot"
PLATS = {BUILDER: "claude-code", GUIDE: "claude-code", VIBE: "vibe", CODEX: "codex", DROID: "droid", COPILOT: "copilot"}
POOL = ("claude-code", "vibe", "codex", "droid", "copilot")


def line(nonce, word="accept"):
    return f"{panel.TAG} {nonce} " + json.dumps({"verdict": word, "codes": ["ok"], "line": "fine"})


class Planted(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        Path(self.root, "main-goal.md").write_text(SHADOW_GOAL, encoding="utf-8")
        for p in (mock.patch.object(shadow, "platforms_of", lambda root, names: [PLATS.get(n) for n in names]),
                  mock.patch.object(shadow, "writers_of", lambda root, names: set()),
                  mock.patch.object(shadow, "switched_off", lambda root, names: set()),
                  mock.patch.object(shadow, "judge_pool", lambda environ=None: POOL),
                  mock.patch.object(shadow, "_limit_names", lambda root, names=(): set()),
                  mock.patch.object(judgelimit, "out_today", lambda root, day=None, now=None: set())):
            p.start()
            self.addCleanup(p.stop)


class QueueFixtures(Planted):
    """The queue pass of the panel (`panelstep.queue_decisions`) with the draw fixed to two judges."""

    def setUp(self):
        super().setUp()
        self.out, self.silent, self.asked = [], set(), []
        roles = panel.Roles(BUILDER, (GUIDE, VIBE))
        for p in (mock.patch.object(shadow, "judges_for", lambda b, names, seed, key, root=None: roles),
                  mock.patch.object(shadow, "log_vote", lambda *a, **k: True),
                  mock.patch.object(shadow, "log_today", lambda root, when=None: WHEN)):
            p.start()
            self.addCleanup(p.stop)

    def judge(self, root, agent, prompt):
        self.asked.append((agent, prompt))
        if agent in self.silent:
            return ""
        return line(prompt.rsplit("Nonce: ", 1)[1].strip())

    def run_rows(self, names, run=None, **kw):
        return panelstep.queue_decisions(self.root, BUILDER, names, run=run or self.judge, when=WHEN, out=self.out.append, seed="ab" * 8,
                                         auto=True, allowed=lambda rid: True, **kw)


class SilentVoteTests(QueueFixtures):
    NAMES = [BUILDER, GUIDE, VIBE, CODEX, DROID, COPILOT]

    def test_three_silent_seats_are_replaced_from_the_roster_until_two_judges_answer(self):
        self.silent = {GUIDE, VIBE, CODEX}
        taskqueue.add(self.root, "decision", "Rename the helper file", "Do it.", WHEN)
        got = self.run_rows(self.NAMES)
        self.assertEqual(got, ["answered"], self.out)
        self.assertEqual(shadow.deferred(self.root), {})
        self.assertFalse(any("gave no verdict" in x or "kept and asked first" in x for x in self.out), self.out)
        self.assertEqual({a for a, _p in self.asked} - self.silent, {DROID, COPILOT})

    def test_a_vote_with_every_judge_silent_is_kept_for_the_head_of_the_next_slice(self):
        self.silent = set(self.NAMES)
        row = taskqueue.add(self.root, "decision", "Rename the helper file", "Do it.", WHEN)
        self.assertEqual(self.run_rows(self.NAMES), ["waits"], self.out)
        self.assertEqual(list(shadow.deferred(self.root)), [row.id])

    def test_one_judgelog_for_a_whole_pass_does_not_keep_a_judge_out_for_the_next_row(self):
        """The queue pass shares one JudgeLog. u-vibe is silent for the first row only; the second row must ask it again (the old log kept it out)."""
        order = []

        def judge(root, agent, prompt):
            order.append(agent)
            if agent == VIBE and order.count(VIBE) <= 2:  # the two asks of the first row (the shape ask and the first)
                return ""
            return line(prompt.rsplit("Nonce: ", 1)[1].strip())
        for n in range(2):
            taskqueue.add(self.root, "decision", f"Plain row {n}", "Do it.", WHEN)
        jl = judgelog.JudgeLog(self.out.append, inner=judge)
        self.run_rows([BUILDER, GUIDE, VIBE], run=jl.run)
        self.assertGreaterEqual(order.count(VIBE), 3, "the second row asked u-vibe again")
        self.assertEqual(sum(1 for x in self.out if x.startswith("Queue decision") and "no verdict" in x), 0, self.out)

    def test_next_vote_clears_the_per_vote_sets_and_keeps_the_counts(self):
        jl = judgelog.JudgeLog(lambda s: None)
        jl.unavailable.add(VIBE)
        jl.silent.add(VIBE)
        jl.per[VIBE] = 3
        jl.next_vote()
        self.assertEqual((jl.unavailable, jl.silent, jl.per), (set(), set(), {VIBE: 3}))


class SilenceLineTests(Planted):
    def test_every_silent_ask_says_judge_cause_and_seconds(self):
        out = []
        jl = judgelog.JudgeLog(out.append, inner=lambda root, agent, prompt: "")
        prompt = "Judge the plan of goal G-0001.\nNonce: abcd1234abcd1234"
        jl.run(Path(self.root), VIBE, prompt)
        said = [x for x in out if x.startswith("Panel judge u-vibe: silent ask, cause ")]
        self.assertEqual(len(said), 1, out)
        self.assertRegex(said[0], r"^Panel judge u-vibe: silent ask, cause [a-z_]+, [0-9.]+ s\.$")


class DeferredOrder(base.Case):
    """Q-1488: the order of a phase, driven through `Driver.vote_waiting` with the fake clock harness of G-0476."""

    def setUp(self):
        super().setUp()
        self.d = self.driver(dataclasses.replace(base.PROJECT, panel=("a", "b", "c"), panel_approves=True), slice_s=2000,
                             environ={**{__import__("deploy.notify", fromlist=["x"]).TOPIC_ENV: base.TOPIC}, "UMWAYI_VOTE_PARALLEL": "1"})
        self.home.mkdir(parents=True, exist_ok=True)
        self.d.p = dataclasses.replace(self.d.p, panel_approves=True)
        tasks = {("G-0001", "T-01"): "needs owner", ("G-0002", "T-01"): "needs owner"}
        state = rootstate.RootState(False, 0, (), tasks, ("G-0007", "G-0008", "G-0009"), {})
        for p in (mock.patch.object(rootstate, "read", return_value=state),
                  mock.patch.object(gs, "read_goal", return_value={"guide": "a", "builder": "b"}),
                  mock.patch.object(gs, "builder_of", return_value="b"),
                  mock.patch.object(gs, "read_task", lambda root, goal, task: {"reason": "leftover"}),
                  mock.patch.object(shadow, "settle", lambda root, file: 0),
                  mock.patch.object(shadow, "platforms_of", lambda root, names: ["claude-code"] * len(list(names))),
                  mock.patch.object(self.d, "seated", return_value=True),
                  mock.patch.object(self.d, "_vote_skipped", return_value=None),
                  mock.patch.object(self.d, "author_ok", return_value=True),
                  mock.patch.object(self.d, "plan_author", return_value=("a", ())),
                  mock.patch.object(self.d, "panel_ok", return_value=True),
                  mock.patch.object(self.d, "clear_task", lambda *a: None)):
            p.start()
            self.addCleanup(p.stop)
        self.d.root.mkdir(parents=True, exist_ok=True)
        Path(self.d.root, "main-goal.md").write_text(SHADOW_GOAL, encoding="utf-8")
        self.order = []

    def run_phases(self):
        def plan(root, goal, guide, names, **kw):
            self.order.append(("plan", goal))
            return "owner"

        def answer(root, goal, task, builder, names, **kw):
            self.order.append(("answer", goal))
            return "owner"
        self.d._reserve_start, self.d._reserve_s, self.d._slice_deadline = 0.0, 100000, 100000.0
        with mock.patch.object(panelstep, "plan", plan), mock.patch.object(panelstep, "answer", answer), \
                mock.patch.object(panelstep, "queue_decisions", lambda *a, **k: []):
            self.d.vote_waiting(phase="answers")
            self.d.vote_waiting(phase="first")
        return self.order

    def test_the_default_order_is_the_newest_plan_and_the_answer_rank(self):
        self.assertEqual(self.run_phases(), [("answer", "G-0001"), ("answer", "G-0002"), ("plan", "G-0009"), ("plan", "G-0008"), ("plan", "G-0007")])

    def test_a_kept_plan_and_a_kept_answer_are_asked_first_even_when_they_are_not_the_oldest_or_the_newest(self):
        shadow.defer_vote(self.d.root, "plan-G-0008", "no_seat")
        shadow.defer_vote(self.d.root, "answer-G-0002-T-01", "judge_at_limit")
        got = self.run_phases()
        self.assertEqual(got, [("answer", "G-0002"), ("answer", "G-0001"), ("plan", "G-0008"), ("plan", "G-0009"), ("plan", "G-0007")])


class QueueOrder(QueueFixtures):
    def test_a_kept_newer_row_is_asked_before_an_older_one(self):
        """The old test kept the OLDER row and could not fail. Here the kept row is the newer one."""
        older = taskqueue.add(self.root, "decision", "Older plain row", "Do it.", WHEN)
        newer = taskqueue.add(self.root, "decision", "Newer plain row", "Do it.", WHEN)
        shadow.defer_vote(self.root, newer.id, "no_seat")
        self.run_rows([BUILDER, GUIDE, VIBE], limit=1)
        self.assertIn(newer.id, self.asked[0][1])
        self.assertNotIn(older.id, self.asked[0][1])


class ChainEnd(base.Case):
    GOAL, TASK = "G-0007", "T-01"

    def setUp(self):
        super().setUp()
        self.d = self.driver(dataclasses.replace(base.PROJECT, panel=("a", "b", "c"), panel_approves=True))
        self.home.mkdir(parents=True, exist_ok=True)
        state = rootstate.RootState(False, 0, (), {(self.GOAL, self.TASK): "needs owner"}, (), {})
        self.asked = []
        for p in (mock.patch.object(rootstate, "read", return_value=state),
                  mock.patch.object(gs, "builder_of", lambda root, goal, task: "a"),
                  mock.patch.object(gs, "read_task", lambda root, goal, task: {"reason": "fix_cap"}),
                  mock.patch.object(shadow, "platforms_of", lambda root, names: ["claude-code"] * len(list(names))),
                  mock.patch.object(shadow, "settle", lambda root, file: 0),
                  mock.patch.object(gapfeed, "cannot_move", lambda root, goal, task: gapfeed.WORD_CANNOT_MOVE),
                  mock.patch.object(self.d, "panel_ok", return_value=True),
                  mock.patch.object(self.d, "recheck_due", return_value=False)):
            p.start()
            self.addCleanup(p.stop)
        self.due = True
        for name, val in (("recheckable", True),):
            p = mock.patch.object(needsyou, name, lambda reason: val)
            p.start()
            self.addCleanup(p.stop)
        for p in (mock.patch.object(needsyou, "recheck_left", lambda root, goal, task, reason: not self.due),
                  mock.patch.object(needsyou, "recheck_count", lambda root, goal, task, reason: 2),
                  mock.patch.object(needsyou, "owner_cause", lambda root, goal, task, reason, shadow=False: None)):
            p.start()
            self.addCleanup(p.stop)
        self.d.root.mkdir(parents=True, exist_ok=True)
        Path(self.d.root, "main-goal.md").write_text(SHADOW_GOAL, encoding="utf-8")

    def answer(self, *a, **kw):
        self.asked.append(a[1:3])
        return "answered_no"

    def skips(self):
        self.d.vote_waiting(answer=self.answer, phase="answers")
        return getattr(self.d, "_answer_skips", [])

    def test_a_task_whose_chain_has_ended_is_answered_although_every_gap_slot_is_held(self):
        skips = self.skips()
        self.assertEqual(self.asked, [(self.GOAL, self.TASK)])
        self.assertEqual(skips, [])

    def test_a_task_with_rechecks_left_still_waits_for_a_free_gap_row(self):
        self.due = False
        skips = self.skips()
        self.assertEqual(self.asked, [])
        self.assertEqual(skips, [f"{self.GOAL} {self.TASK} gap_slots_full"])


class AmendFixtures(Planted):
    def setUp(self):
        super().setUp()
        self.said, self.asked = [], []
        self.record = {"id": "A-0003", "status": amend.OPEN}
        for p in (mock.patch.object(amend, "stopped", lambda root: False),
                  mock.patch.object(amend, "show", lambda root, aid: self.record),
                  mock.patch.object(amend, "_judge_prompt", lambda record, nonce: "Judge the amendment.\nNonce: " + nonce),
                  mock.patch.object(amend, "record_vote", self.record_vote),
                  mock.patch.object(amendvote, "_send", return_value=True)):
            p.start()
            self.addCleanup(p.stop)
        self.silent = set()

    def record_vote(self, root, aid, judges, texts, nonce, today=None, now=None, send=None):
        self.voted = (judges, texts)
        return {"id": aid, "status": amend.ACCEPTED}

    def ask(self, root, name, prompt):
        self.asked.append(name)
        return "" if name in self.silent else line(prompt.rsplit("Nonce: ", 1)[1].strip())


class AmendVoteTests(AmendFixtures):
    def test_with_no_draw_the_roster_fallback_gives_two_judges_of_two_platforms(self):
        names = [GUIDE, VIBE, CODEX]  # the author is names[0]: judges_for finds no judge, the fallback takes the other two seats
        with mock.patch.object(shadow, "judges_for", side_effect=panel.PanelError("a helper of the panel has no agent that may judge")):
            got = amendvote.start_vote(self.root, "A-0003", GUIDE, names, run=self.ask, today=WHEN)
        self.assertEqual(got["status"], amend.ACCEPTED)
        self.assertEqual({n for n, _p in self.voted[0]}, {VIBE, CODEX})

    def test_a_silent_judge_is_replaced_from_the_roster_and_the_vote_finishes(self):
        names = [GUIDE, VIBE, CODEX, DROID]
        self.silent = {VIBE}
        roles = panel.Roles(GUIDE, (VIBE, CODEX))
        said = []
        with mock.patch.object(shadow, "judges_for", lambda *a, **k: roles):
            got = amendvote.start_vote(self.root, "A-0003", GUIDE, names, run=self.ask, today=WHEN, out=said.append)
        self.assertEqual(got["status"], amend.ACCEPTED)
        self.assertEqual({n for n, _p in self.voted[0]}, {CODEX, DROID})
        self.assertTrue(any("sits in" in x for x in said), said)

    def test_when_no_seat_is_free_the_vote_is_kept_and_the_error_is_whole(self):
        names = [GUIDE, VIBE]
        with mock.patch.object(shadow, "judges_for", side_effect=panel.PanelError("a helper of the panel has no agent that may judge (the seats: x, y, z)")):
            with self.assertRaises(amend.AmendError) as ctx:
                amendvote.start_vote(self.root, "A-0003", GUIDE, names, run=self.ask, today=WHEN)
        self.assertIn("(the seats: x, y, z)", str(ctx.exception))
        self.assertIn("kept and asked first in the next slice", str(ctx.exception))
        self.assertEqual(shadow.deferred(self.root), {"A-0003": "no_seat"})

    def test_outside_shadow_mode_nothing_changes(self):
        Path(self.root, "main-goal.md").write_text("# Main goal\n\n## Current module\n\nOther\n", encoding="utf-8")
        with mock.patch.object(shadow, "judges_for", side_effect=panel.PanelError("nope")):
            with self.assertRaises(amend.AmendError) as ctx:
                amendvote.start_vote(self.root, "A-0003", GUIDE, [GUIDE, VIBE, CODEX], run=self.ask, today=WHEN)
        self.assertEqual(str(ctx.exception), "refused: the panel cannot judge (nope). Nothing was changed.")
        self.assertEqual(shadow.deferred(self.root), {})


class AmendLaneLine(AmendFixtures):
    def test_the_failure_line_prints_the_whole_cause(self):
        long_cause = "refused: the panel cannot judge (a helper of the panel has no agent that may judge: " + "x" * 120 + "). Nothing was changed."
        said = []
        with mock.patch.object(amend, "unmatched_shapes", lambda root, today: []), \
                mock.patch.object(amend, "list_all", lambda root: [("A-0003", amend.NEW_RULE, "auto-yes-x", amend.OPEN)]), \
                mock.patch.object(amend, "refuse_never", lambda root, aid, today: None), \
                mock.patch.object(amendvote, "start_vote", side_effect=amend.AmendError(long_cause)):
            amendlane.run(self.root, [GUIDE, VIBE, CODEX], today=WHEN, out=said.append)
        self.assertIn(amendlane.LINE_FAILED.format(aid="A-0003", rule="auto-yes-x", step="the vote", why=long_cause), said)


class AskTimer(GoalCase):
    H = 3600

    def parked(self, reason="ask"):
        (self.root / "main-goal.md").write_text(SHADOW_GOAL, encoding="utf-8")
        goal = self.approved()
        self.move(goal, "T-01", "needs owner", reason)
        return goal

    def sweep(self):
        for r in taskqueue.open_tasks(self.root):
            taskqueue.close(self.root, r.id, self.when, reason="test: no panel work")
        return gs.deny_expired(self.root, when=self.when, now=self.clock())

    def test_a_renewed_ask_that_the_panel_may_decide_is_never_denied_by_the_timer(self):
        goal = self.parked()
        self.clock.advance(2 * self.H + gs.PANEL_GRACE_S + 5)
        self.assertEqual(self.sweep(), [])  # the first expiry renews
        for _ in range(3):  # the second and later expiries used to deny
            self.clock.advance(2 * self.H + gs.PANEL_GRACE_S + 5)
            self.assertEqual(self.sweep(), [])
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")

    def test_the_panels_late_answer_is_taken_after_the_second_expiry(self):
        goal = self.parked()
        self.clock.advance(2 * self.H + gs.PANEL_GRACE_S + 5)
        self.sweep()
        self.clock.advance(2 * self.H + gs.PANEL_GRACE_S + 5)
        self.sweep()
        gs.answer_approval(self.root, goal, "T-01", "yes", when=self.when, now=self.clock(), panel=True)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "queued")

    def test_a_wait_that_is_the_owners_alone_is_still_denied_after_its_renewal(self):
        goal = self.parked()
        self.clock.advance(2 * self.H + gs.PANEL_GRACE_S + 5)
        self.sweep()
        self.clock.advance(2 * self.H + gs.PANEL_GRACE_S + 5)
        with mock.patch.object(needsyou, "owner_cause", lambda root, goal, task, reason, shadow=False: "money"):
            self.assertEqual(self.sweep(), [(goal, "T-01")])


class PlanCap(unittest.TestCase):
    def test_the_cap_holds_outside_shadow_mode_and_not_in_it(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertTrue(driver.cap_applies(root))  # no main goal: not shadow mode
            Path(root, "main-goal.md").write_text(SHADOW_GOAL, encoding="utf-8")
            self.assertFalse(driver.cap_applies(root))
            Path(root, "main-goal.md").write_text("# Main goal\n\n## Current module\n\nOther\n", encoding="utf-8")
            self.assertTrue(driver.cap_applies(root))


class PlanCapInPass(base.Case):
    def test_five_waiting_plans_are_all_voted_in_shadow_mode(self):
        d = self.driver(dataclasses.replace(base.PROJECT, panel=("a", "b", "c"), panel_approves=True), slice_s=2000,
                        environ={__import__("deploy.notify", fromlist=["x"]).TOPIC_ENV: base.TOPIC, "UMWAYI_VOTE_PARALLEL": "1"})
        self.home.mkdir(parents=True, exist_ok=True)
        plans = tuple(f"G-000{n}" for n in range(1, 6))
        state = rootstate.RootState(False, 0, (), {}, plans, {})
        voted, said = [], []
        d.out = said.append
        for p in (mock.patch.object(rootstate, "read", return_value=state),
                  mock.patch.object(shadow, "settle", lambda root, file: 0),
                  mock.patch.object(d, "_vote_skipped", return_value=None),
                  mock.patch.object(d, "author_ok", return_value=True),
                  mock.patch.object(d, "plan_author", return_value=("a", ())),
                  mock.patch.object(d, "panel_ok", return_value=True)):
            p.start()
            self.addCleanup(p.stop)
        d.root.mkdir(parents=True, exist_ok=True)
        Path(d.root, "main-goal.md").write_text(SHADOW_GOAL, encoding="utf-8")
        d._reserve_start, d._reserve_s, d._slice_deadline = 0.0, 100000, 100000.0

        def plan(root, goal, guide, names, **kw):
            voted.append(goal)
            return "owner"
        with mock.patch.object(panelstep, "plan", plan), mock.patch.object(panelstep, "queue_decisions", lambda *a, **k: []):
            d.vote_waiting(phase="first")
        self.assertEqual(len(voted), 5, said)
        self.assertFalse(any("plan_cap" in x for x in said), said)


if __name__ == "__main__":
    unittest.main()
