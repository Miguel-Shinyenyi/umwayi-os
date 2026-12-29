"""G-0618: the panel flow faults of e2e 28. Fakes only: no network, no subprocess."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, judgelog, judgeprime, judgeslice, notify, panelstep, shadow
from tests import test_deploy_driver as td
from umwayi import panel, roleseats

N = "ab12cd34"


def prompt():
    return f"You are a judge.\nNonce: {N}"


GOOD = f"{panel.TAG} {N} " + json.dumps({"verdict": "accept", "codes": ["ok"], "line": "fine"})


class Fake:
    def __init__(self, answers, **note):
        self.answers, self.note, self.n = list(answers), note, 0

    def __call__(self, root, agent, p, *a, **kw):
        self.n += 1
        shadow._note(self.note.get("why", "ran"), self.note.get("code", 0), self.note.get("limit", False),
                     klass=self.note.get("klass"), refusal=self.note.get("refusal"))
        return self.answers.pop(0)


class CountAfterTheAsks(unittest.TestCase):
    def run_log(self, answers, **note):
        lines = []
        ticks = iter(range(100, 400))
        log = judgelog.JudgeLog(lines.append, inner=Fake(answers, **note), clock=lambda: float(next(ticks)))
        log.run(None, "u-x", prompt())
        return lines

    def test_a_retry_that_gives_a_verdict_never_counts_the_first_reply(self):
        lines = self.run_log(["prose", GOOD])
        text = " ".join(lines)
        self.assertNotIn("counted as reject", text)
        self.assertIn("answered with a verdict (accept, ok)", text)

    def test_the_count_comes_once_after_the_last_ask(self):
        lines = self.run_log(["prose", "prose", "prose"])
        counted = [i for i, x in enumerate(lines) if "counted as an abstention (unclear)" in x]  # G-0681d on purpose: the last ask without a verdict line is an abstention, not a reject
        self.assertEqual(len(counted), 1, lines)
        self.assertEqual(counted[0], len(lines) - 1, lines)
        self.assertIn("asked again before its vote counts", lines[0])

    def test_the_limit_class_and_the_limit_words_agree(self):
        lines = self.run_log([""], why="no_finish", code=None, klass="usage_limit")
        self.assertIn("limit words: yes", lines[0])
        self.assertIn("exit class usage_limit", lines[0])

    def test_a_refusal_for_the_limit_says_limit_words_yes(self):
        lines = self.run_log([""], code=2, klass="refused", refusal={"words": "limit", "until": None})
        self.assertIn("limit words: yes", lines[0])
        self.assertTrue(any("refused by agent run (limit)" in x for x in lines), lines)

    def test_a_refusal_for_another_word_keeps_limit_words_no(self):
        lines = self.run_log([""], code=2, klass="refused", refusal={"words": "gate", "until": None})
        self.assertIn("limit words: no", lines[0])


class SliceCounts(unittest.TestCase):
    def test_every_program_adds_to_one_slice_count(self):
        with tempfile.TemporaryDirectory() as d:
            judgeslice.begin(d, "s1")
            judgelog.reset_counts()
            judgelog._bump(d, "runs")
            judgelog._bump(d, "runs")
            judgelog.COUNTS["runs"] = 0  # another program: its own memory is empty
            judgeslice.tally(d, "runs", 3)
            self.assertEqual(judgelog.counts_line(d), "Judge runs: 5, slow_start: 0, timeout: 0")
            self.assertEqual(judgelog.counts_line(), "Judge runs: 0, slow_start: 0, timeout: 0")
            judgeslice.begin(d, "s2")
            self.assertEqual(judgeslice.tallies(d), {})
            judgelog.reset_counts()

    def test_the_file_keeps_its_old_shape_while_no_count_is_in_it(self):
        with tempfile.TemporaryDirectory() as d:
            judgeslice.begin(d, "s1")
            data = json.loads((Path(d) / judgeslice.FILE).read_text(encoding="utf-8"))
            self.assertEqual(data, {"count": {}, "out": [], "slice": "s1"})

    def test_a_bad_key_counts_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(judgeslice.tally(d, "nope"), 0)
            self.assertEqual(judgeslice.tally(d, "votes", -1), 0)


class VoteCounts(td.Case):
    def test_votes_and_turns_add_up_over_passes(self):
        d = self.driver()
        d.root.mkdir(parents=True, exist_ok=True)
        self.assertEqual(d._tally("votes", 4), 4)
        self.assertEqual(d._tally("votes", 2), 6)
        self.assertEqual(d._tally("turns", 0), 0)
        d._tally("turns", 1)
        self.assertEqual(d._tally("turns", 0), 1)


class HeldJudge(unittest.TestCase):
    def test_a_judge_with_a_live_hold_mark_is_not_drawn_and_a_note_alone_holds_nobody(self):
        with tempfile.TemporaryDirectory() as d:
            now = time.time()
            said = []
            judgeprime.note_refusal(d, "u-droid", now=now - 4000)  # N42 (E57-10): a note alone holds nobody
            self.assertEqual(judgeprime.hold_due(d, ["u-droid", "u-opencode"], said.append, now), set())
            judgeprime.note_refusal(d, "u-droid", now=now, out=said.append)  # the second refusal holds it
            held = judgeprime.hold_due(d, ["u-droid", "u-opencode"], said.append, now)
            self.assertEqual(held, {"u-droid"})
            self.assertEqual(said, [judgeprime.LINE_HOLD % "u-droid"], "the hold is written once")

    def test_nobody_is_held_without_a_note(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(judgeprime.hold_due(d, ["u-a", "u-b"]), set())
            self.assertEqual(judgeprime.hold_due("/no/such/root", None), set())


class WaitsWords(unittest.TestCase):
    def test_the_first_pass_gate_does_not_say_the_slice_time_is_used_up(self):
        def hold():
            return False
        hold.later = True
        line = panelstep._waits_line("answer", hold)
        self.assertNotIn("used up", line)
        self.assertIn("rechecks of this slice", line)

    def test_a_real_time_gate_keeps_the_old_line(self):
        self.assertEqual(panelstep._waits_line("plan", lambda: False), panelstep.LINE_WAITS % "plan")


class OwnerOnly(unittest.TestCase):
    def only(self, rec, passed=False, rows=(), **kw):
        with mock.patch("umwayi.goalstate.read_task", return_value=rec), \
                mock.patch.object(panelstep, "tester_all_passed", return_value=passed), \
                mock.patch.object(panel, "may_turn_on", return_value=(True, "")):
            return panelstep.owner_only("/x", "G-M1", "T-01", auto=kw.get("auto", True), environ={}, rows=rows)

    def test_an_ask_blocked_on_a_write_is_never_answered_so_no_judge_runs(self):
        got = self.only({"reason": "ask", "blocked": {"answer": "No", "type": "tool_write"}})
        self.assertEqual(got, ("ask", "a rule blocks a tool that is not a read"))

    def test_an_ask_blocked_on_a_read_may_be_answered_so_the_judges_run(self):
        read_block = {"answer": "No", "type": "tool_read"}
        self.assertTrue(panel.may_answer("ask", read_block, 0), "tool_read is in panel.READ_TYPES")
        self.assertIsNone(self.only({"reason": "ask", "blocked": read_block}))

    def test_unclear_after_a_tester_pass_is_voted(self):
        self.assertIsNone(self.only({"reason": "unclear", "blocked": None}, passed=True))
        self.assertEqual(self.only({"reason": "unclear", "blocked": None}, passed=False)[0], "unclear")

    def test_gap_reasons_are_never_skipped(self):
        for word in panelstep.GAP_REASONS:
            self.assertIsNone(self.only({"reason": word, "blocked": None}))

    def test_a_hand_run_vote_and_too_few_rows_are_still_voted(self):
        rec = {"reason": "ask", "blocked": {"answer": "No", "type": "tool_write"}}
        self.assertIsNone(self.only(rec, auto=False))
        with mock.patch("umwayi.goalstate.read_task", return_value=rec), \
                mock.patch.object(panelstep, "tester_all_passed", return_value=False), \
                mock.patch.object(panel, "may_turn_on", return_value=(False, "")):
            self.assertIsNone(panelstep.owner_only("/x", "G-M1", "T-01", auto=True, environ={}, rows=()))

    def test_a_fault_asks_the_judges(self):
        with mock.patch("umwayi.goalstate.read_task", side_effect=OSError):
            self.assertIsNone(panelstep.owner_only("/x", "G-M1", "T-01", auto=True, environ={}))


class RowsOnce(unittest.TestCase):
    def test_a_row_named_before_is_not_named_again(self):
        first = notify.Message("rows:Q-1,Q-2", "owner", "x")
        got = notify.rows_once([first], [], "self")
        self.assertEqual([m.key for m in got], ["rows:Q-1,Q-2"])
        sent = ["rows:Q-1,Q-2", "row:Q-1", "row:Q-2"]
        later = notify.Message("rows:Q-1,Q-2,Q-3", "owner", "x")
        got = notify.rows_once([later], sent, "self")
        self.assertEqual([m.key for m in got], ["rows:Q-3"])
        self.assertIn("1 queue decision(s) wait for you (Q-3)", got[0].text)
        self.assertEqual(notify.rows_once([first], sent, "self"), [])

    def test_other_messages_pass_unchanged(self):
        m = notify.Message("plans:G-1", "owner", "x")
        self.assertEqual(notify.rows_once([m], ["row:Q-1"], "self"), [m])

    def test_tell_sends_the_new_row_only(self):
        class St:
            kill, tasks, plans, pulls, spent_uu, owner_rows = False, {}, (), {}, 0, ("Q-0001", "Q-0002")
        sent_texts = []
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "state.json"
            env = {notify.TOPIC_ENV: "umwayi-test-topic-abc"}

            def post(url, data, headers):
                sent_texts.append(data.decode())
                return 200
            notify.tell("self", "2026-12-24", None, St, 100, path, env, post=post, log=lambda *_: None)
            St.owner_rows = ("Q-0001", "Q-0002", "Q-0003")
            notify.tell("self", "2026-12-24", None, St, 100, path, env, post=post, log=lambda *_: None)
        rows = [t for t in sent_texts if "queue decision" in t and "wait for you" in t]
        self.assertEqual(len(rows), 2, sent_texts)
        self.assertIn("2 queue decision(s)", rows[0])
        self.assertIn("1 queue decision(s) wait for you (Q-0003)", rows[1])


class TellAfterThePanel(td.Case):
    def test_the_owner_is_told_after_the_panel_step_of_the_same_slice(self):
        d = self.driver()
        order = []
        d.prepare = lambda: None
        d.warm_opencode = d.signin_marks = lambda: None
        d.start_judge_slice = d.care_root = d.record_merged = d.care_goals = d.stop_old_plans = d.revet_plans = lambda: None
        d.push_seeded_main_goal = lambda: "none"
        d.push_seeded_queue = d.print_spent = d.ask_main_goal = d.log_helpers = d.make_clip = d.maybe_scan = lambda *a, **k: None
        d.maybe_scan_dead = d.boot_first_goal = d.print_boot_today = d.seat_summary = d.review_wait = lambda *a, **k: None
        d.slice = lambda *a, **k: driver.Result(0, "loop_ended")
        d.panel_steps = lambda *a, **k: order.append("panel")
        d.tell = lambda *a, **k: order.append("tell")
        d.loop_restart_wanted = lambda result: False
        d.run()
        self.assertIn("panel", order)
        self.assertEqual(order[-2:], ["panel", "tell"], order)


if __name__ == "__main__":
    unittest.main()
