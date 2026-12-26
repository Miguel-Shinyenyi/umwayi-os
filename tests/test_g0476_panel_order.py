"""G-0476 (e2e eleven): the order of one panel phase, a primer that ends in a limit or a refusal, and queue rows with their rechecks used.
All with fakes: a fake clock and fake judges that count asks and seconds; no Modal run, no helper CLI."""
import dataclasses
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, judgelog, judgeprime, panelstep, rootstate, shadow
from tests.test_deploy_driver import Case, PROJECT
from tests.test_g0415_judge_why import prompt
from umwayi import goalstate as gs, queuedecide

ASK_S = 20  # one judge ask takes 20 s


def driver_environ():
    from deploy import notify
    from tests.test_deploy_driver import TOPIC
    return {notify.TOPIC_ENV: TOPIC}


class OrderTests(Case):
    def setUp(self):
        super().setUp()
        self.events, self.asks = [], 0
        self.d = self.driver(dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_approves=True), slice_s=2000,
                         environ={**driver_environ(), "UMWAYI_VOTE_PARALLEL": "1"})  # G-0697a: this pin is the turn order and a fake clock; with two workers the start order of two asks is a thread race (the printed order and the batch order stay as ranked, see tests/test_g0696b_votes_image_draw.py)
        self.home.mkdir(parents=True, exist_ok=True)
        tasks = {("G-0001", "T-01"): "needs owner", ("G-0002", "T-01"): "needs owner", ("G-0003", "T-01"): "needs owner",
                 ("G-0004", "T-01"): "needs owner"}
        self.reasons = {("G-0001", "T-01"): "ask", ("G-0002", "T-01"): "unclear", ("G-0003", "T-01"): "leftover", ("G-0004", "T-01"): "leftover"}
        state = rootstate.RootState(False, 0, (), tasks, ("G-0009",), {})
        for p in (mock.patch.object(rootstate, "read", return_value=state),
                  mock.patch.object(gs, "read_goal", return_value={"guide": "a", "builder": "b"}),
                  mock.patch.object(gs, "builder_of", return_value="b"),
                  mock.patch.object(gs, "read_task", lambda root, goal, task: {"reason": self.reasons[(goal, task)]}),
                  mock.patch.object(self.d, "seated", return_value=True),
                  mock.patch.object(self.d, "_vote_skipped", return_value=None),
                  mock.patch.object(self.d, "clear_task", lambda *a: None)):
            p.start()
            self.addCleanup(p.stop)

    def run_phase(self, plan_asks=8):
        """A phase of 600 s: 4 needs you rows, 1 plan vote, 30 queue rows; every ask takes 20 s on the fake clock."""
        self.clock = 1000.0
        self.d._reserve_start, self.d._reserve_s, self.d._slice_deadline = 1000.0, 600, 1600.0
        queue_rows = []

        def ask(n):
            self.asks += n
            self.clock += n * ASK_S

        def plan(root, goal, guide, names, **kw):
            self.events.append(("plan", goal))
            ask(plan_asks)
            return "owner"

        def answer(root, goal, task, builder, names, **kw):
            self.events.append(("answer", goal))
            ask(2)
            return "owner"

        def queue(root, author, names, time_ok=None, hard_ok=None, **kw):
            for n in range(30):
                if n >= 3 and not time_ok():
                    break
                queue_rows.append(self.clock)
                self.events.append(("queue", n))
                ask(2)
            return []
        with mock.patch.object(panelstep, "plan", plan), mock.patch.object(panelstep, "answer", answer), \
                mock.patch.object(panelstep, "queue_decisions", queue):
            self.d.vote_waiting(phase="answers")
            self.events.append(("pulls", None))  # judge_new and merge_judged run here
            self.d.vote_waiting(phase="first")
        return queue_rows

    def test_four_needs_you_rows_get_their_turn_before_the_plan_and_the_queue(self):
        rows = self.run_phase()
        kinds = [k for k, _ in self.events]
        self.assertEqual(kinds[:6], ["answer"] * 4 + ["pulls", "plan"], self.events)
        self.assertEqual([g for k, g in self.events if k == "answer"], ["G-0003", "G-0004", "G-0002", "G-0001"],
                         "leftover first, then the unclear check, then the budget ask")
        self.assertEqual(kinds.count("answer"), 4)
        self.assertEqual(kinds[6:], ["queue"] * kinds.count("queue"))
        self.assertGreaterEqual(kinds.count("queue"), 3)
        self.assertLess(kinds.count("queue"), 30)
        self.assertLessEqual(rows[-1] - rows[0], 0.5 * 600, "the queue steps took at most half of the reserve")

    def test_a_plan_vote_that_overruns_cannot_take_the_answers_time(self):
        self.run_phase(plan_asks=20)  # 400 s: it spends most of the reserve
        kinds = [k for k, _ in self.events]
        self.assertEqual(kinds[:6], ["answer"] * 4 + ["pulls", "plan"])
        self.assertEqual(kinds.count("queue"), 3, "the queue step keeps only its first three rows")

    def test_the_answers_phase_returns_before_the_plans_and_the_first_phase_does_not_ask_them_again(self):
        self.run_phase()
        self.assertEqual([g for k, g in self.events if k == "answer"].count("G-0001"), 1)


class PrimerOutTests(unittest.TestCase):
    def before(self, klass):
        lines, turns = [], []
        with mock.patch.object(judgeprime, "_session", return_value=("droid", "droid-key")), \
                mock.patch.object(judgeprime.helpersession, "read_record", return_value=None):
            got = judgeprime.before_vote("/r", "u-droid", "droid", prompt(), lambda t: turns.append(t) or 2, ("droid",),
                                         out=lines.append, ended=lambda: klass)
        return got, lines, turns

    def test_a_primer_that_ends_in_a_limit_a_refusal_or_no_login_is_not_followed_by_an_ask(self):
        for klass in ("usage_limit", "refused", "no_login"):
            got, lines, turns = self.before(klass)
            self.assertIsInstance(got, judgeprime.Out)
            self.assertEqual((got.klass, len(turns)), (klass, 1))
            self.assertEqual(lines, [judgeprime.LINE_OUT % ("u-droid", klass)])

    def test_another_class_or_none_goes_on_with_the_vote(self):
        for klass in (None, "other", "timed_out"):
            got, lines, _ = self.before(klass)
            self.assertNotIsInstance(got, judgeprime.Out)
            self.assertEqual(got, prompt())

    def test_agent_run_spends_one_process_not_two_and_the_judge_is_marked_out(self):
        root = tempfile.mkdtemp()
        procs = []
        later = time.strftime("%Y-%m-%d %H:%M", time.gmtime(time.time() + 3600))  # the return time must lie in the future on any day
        refusal = f"umwayi: nothing was started (exit 2): every model is used up until {later} UTC"

        def fake_proc(r, helper, text):
            procs.append(text)
            return subprocess.CompletedProcess([], 2, stdout="", stderr=refusal)
        lines = []
        with mock.patch.object(shadow, "_proc", fake_proc), \
                mock.patch.object(judgeprime, "_session", return_value=("droid", "droid-key")), \
                mock.patch.object(judgeprime.helpersession, "read_record", return_value=None), \
                mock.patch("deploy.seatwire.pick", return_value=None):
            log = judgelog.JudgeLog(lines.append, inner=shadow._agent_run, clock=lambda: 1.0)
            log.run(root, "u-droid", prompt())
        self.assertEqual(len(procs), 1, "only the primer ran; the ask was not made and the 62 s are not spent twice")
        self.assertIn(judgeprime.primer_text(), procs[0])
        self.assertEqual(shadow._LAST.get("klass"), "usage_limit")
        from deploy import judgelimit
        self.assertIn("u-droid", judgelimit.out_today(root))


class QueueRechecksTests(unittest.TestCase):
    def rows(self, n):
        return [mock.Mock(id=f"Q-M{i:04d}", title="t", recommendation="r") for i in range(n)]

    def test_a_row_with_five_rechecks_used_costs_no_ask_in_any_slice(self):
        root = tempfile.mkdtemp()
        rows = self.rows(7)
        for r in rows:
            for _ in range(queuedecide.MAX_RECHECKS):
                queuedecide.bump(root, r.id)
        asked, said = [], []
        for _slice in range(3):
            with mock.patch.object(queuedecide.taskqueue, "list_rows", lambda *a, **k: rows), \
                    mock.patch.object(panelstep.shadow, "judges_for", side_effect=lambda *a, **k: asked.append(1)):
                panelstep.queue_decisions(root, "b", ["a"], auto=True, allowed=lambda r: True, time_ok=lambda: True, out=said.append)
        self.assertEqual(asked, [], "no judge was seated and no ask was made for a row that used its rechecks")
        self.assertEqual(len([x for x in said if "5 rechecks used" in x]), 7, "G-0544: the 7 rows are told to the owner once, not in each slice")

    def test_a_row_is_asked_once_in_one_phase_and_its_count_goes_up_by_one(self):
        root = tempfile.mkdtemp()
        rows = self.rows(2)
        asked = []
        with mock.patch.object(queuedecide.taskqueue, "list_rows", lambda *a, **k: rows), \
                mock.patch.object(panelstep.shadow, "judges_for", side_effect=lambda b, n, s, key, root=None: asked.append(key) or (_ for _ in ()).throw(
                    panelstep.panel.PanelError("x"))):
            panelstep.queue_decisions(root, "b", ["a"], auto=True, allowed=lambda r: True, time_ok=lambda: True, out=lambda t: None)
        self.assertEqual(asked, ["queue Q-M0000", "queue Q-M0001"])


if __name__ == "__main__":
    unittest.main()
