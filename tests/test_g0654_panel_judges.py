"""G-0654 (Modal run e2e30, cluster C3: judge quality and cost). Real `_vote_text`, `queue_decisions`, `judgecache`, `shadow.prefer_informed`
in a temporary root; the only stand ins are the judge run and the data rule. Method copied from a quorum (two of three decide, the third
seat breaks a tie), from the Kubernetes API server (a decided version is not decided again) and from CI job runners (independent jobs
run at the same time).

1. A judge without the main goal gives its seat to one that has it (the reserve first).
2. A split with the reserve left is broken by the reserve judge: no recheck round.
3. A split whose verdicts are all replays of this slice counts no round and runs no judge.
4. `not asked again` is one line per judge and subject, not one per ask.
5. The two judges of a round run at the same time.
6. The recheck line names the cause (split or silent).
7. `Draw: ... kept in reserve` no longer calls a last place a reserve, and the repeat line says why.
"""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import judgecache, panelstep, shadow
from tests.test_g0437_panel_answers_needs_you import RoundCase
from tests.test_g0640_panel_waste import Base, PLAN
from umwayi import headroom, panel, queuedecide, rolerotation, taskqueue

PLATFORMS = {"u-guide": "claude-code", "u-copilot": "copilot", "u-opencode": "opencode", "u-builder": "kiro"}
MEMBERS = list(PLATFORMS.items())


class Seats(unittest.TestCase):
    def test_a_judge_without_the_main_goal_gives_its_seat_to_the_reserve(self):
        roles = panel.Roles("u-builder", ("u-copilot", "u-opencode"), False, "u-guide", 3)
        got = shadow.prefer_informed(roles, MEMBERS, "kiro", lambda n: n != "u-copilot")
        self.assertEqual(got.judges, ("u-guide", "u-opencode"))
        self.assertEqual(got.reserve, "u-copilot", "the judge that gave up its seat waits in reserve")
        self.assertEqual(got.vote, 3)

    def test_nothing_moves_when_nobody_else_has_the_goal_or_all_have_it(self):
        roles = panel.Roles("u-builder", ("u-copilot", "u-opencode"), False, "u-guide")
        self.assertIs(shadow.prefer_informed(roles, MEMBERS, "kiro", lambda n: False), roles)
        self.assertIs(shadow.prefer_informed(roles, MEMBERS, "kiro", lambda n: True), roles)

    def test_the_stand_in_is_never_of_the_authors_helper_or_of_the_other_judges_helper(self):
        roles = panel.Roles("u-builder", ("u-copilot", "u-opencode"), False, None)
        members = MEMBERS + [("u-copilot2", "copilot"), ("u-kiro", "kiro")]
        got = shadow.prefer_informed(roles, members, "kiro", lambda n: n in ("u-copilot2", "u-kiro", "u-opencode"))
        self.assertEqual(got.judges, ("u-copilot2", "u-opencode"))  # the kiro agent is the author's helper: not drawn

    def test_a_fault_in_the_data_rule_leaves_the_draw(self):
        roles = panel.Roles("u-builder", ("u-copilot", "u-opencode"), False, "u-guide")

        def boom(n):
            raise OSError("x")
        self.assertIs(shadow.prefer_informed(roles, MEMBERS, "kiro", boom), roles)


class Voting(Base):
    def test_not_asked_again_is_one_line_per_judge_and_subject(self):
        self.answers = {"a": ("accept", ("ok",)), "b": ("reject", ("tests_missing",))}
        self.vote()
        self.vote()
        self.vote(note="another note")  # a changed input is asked again, and says nothing new
        lines = [x for x in self.said if "is not asked again" in x]
        self.assertEqual(len(lines), 2, self.said)
        self.assertEqual(sorted(x.split()[2] for x in lines), ["a", "b"])

    def test_the_two_judges_of_a_round_run_at_the_same_time(self):
        gate = threading.Barrier(2, timeout=5)
        seen = []

        def run(root, agent, prompt):
            gate.wait()  # serial runs never meet here and the barrier breaks
            seen.append(agent)
            nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
            return f"{panel.TAG} {nonce} " + json.dumps({"verdict": "accept", "codes": ["ok"], "line": "x"})
        roles = SimpleNamespace(judges=("a", "b"))
        first, second, rounds = panelstep._vote_text(self.root, PLAN, "Q?", roles, run, nonce=lambda: "%016x" % next(self.counter),
                                                     data="plan", out=self.said.append)
        self.assertEqual(sorted(seen), ["a", "b"])
        self.assertEqual((first.verdict, second.verdict, rounds), ("accept", "accept", 1))

    def test_the_first_judges_answer_is_first_whatever_finishes_first(self):
        def run(root, agent, prompt):
            nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
            word = "accept" if agent == "a" else "reject"
            return f"{panel.TAG} {nonce} " + json.dumps({"verdict": word, "codes": ["ok"] if word == "accept" else ["tests_missing"], "line": "x"})
        roles = SimpleNamespace(judges=("a", "b"))
        first, second, _ = panelstep._vote_text(self.root, PLAN, "Q?", roles, run, nonce=lambda: "%016x" % next(self.counter), data="plan",
                                                out=self.said.append, single=False, note="n")
        self.assertEqual((first.verdict, second.verdict), ("accept", "reject"))


class Tiebreak(unittest.TestCase):
    def test_the_reserve_breaks_a_split_two_against_one(self):
        roles = panel.Roles("b", ("j1", "j2"), False, "r1")
        acc, rej = panel.Verdict("accept", ("ok",), "x"), panel.Verdict("reject", ("tests_missing",), "y")
        said = []
        got = panelstep._tiebreak(roles, acc, rej, "Q-M0200", lambda r: panel.Verdict("reject", ("tests_missing",), "z"), said.append)
        self.assertEqual(got[0].judges, ("j2", "r1"))
        self.assertEqual((got[1].verdict, got[2].verdict), ("reject", "reject"))
        self.assertEqual(said, [panelstep.LINE_TIEBREAK % ("Q-M0200", "r1", "j2")])

    def test_no_reserve_a_silent_reserve_or_agreeing_judges_change_nothing(self):
        acc, rej = panel.Verdict("accept", ("ok",), "x"), panel.Verdict("reject", ("tests_missing",), "y")
        asked = []
        for roles, a, b, third in ((panel.Roles("b", ("j1", "j2")), acc, rej, rej),
                                   (panel.Roles("b", ("j1", "j2"), False, "r1"), acc, rej, None),
                                   (panel.Roles("b", ("j1", "j2"), False, "r1"), acc, acc, rej),
                                   (panel.Roles("b", ("j1", "j2"), False, "r1"), acc, None, rej)):
            got = panelstep._tiebreak(roles, a, b, "Q-1", lambda r, third=third: asked.append(1) or third, lambda s: None)
            self.assertEqual(got, (roles, a, b))
        self.assertEqual(len(asked), 1, "only a real split with a reserve asks the reserve")


class Queue(RoundCase):
    def setUp(self):
        super().setUp()
        self.calls = []

    def judge(self, root, agent, prompt):
        self.calls.append(agent)
        return super().judge(root, agent, prompt)

    def slice(self, **kw):
        return panelstep.queue_decisions(self.root, "claude-build", ["claude-build", "muse-code", "opencode"], run=self.judge, when=self.when,
                                         out=self.out.append, seed="ab" * 8, auto=True, allowed=lambda rid: True, limit=12, **kw)

    def test_the_same_split_in_one_slice_counts_one_round_and_runs_no_judge_again(self):
        self.verdicts = {"muse-code": "accept", "opencode": "reject"}
        row = taskqueue.add(self.root, "decision", "Rename helper one", "Do it.", self.when)
        self.assertEqual(self.slice(), ["recheck"], self.out)
        used = list(self.calls)
        self.assertEqual(queuedecide.count(self.root, row.id), 1)
        for _ in range(4):  # the five rechecks of e2e30 in one minute
            self.slice()
        self.assertEqual(queuedecide.count(self.root, row.id), 1, "a replay is no round")
        self.assertEqual(self.calls, used, "no judge runs again for the same input")
        said = [x for x in self.out if "did not agree (one accept" in x]
        self.assertEqual(len(said), 1, self.out)
        self.assertEqual(len([x for x in self.out if "so no recheck is counted" in x]), 1, self.out)

    def test_a_split_is_broken_by_the_reserve_and_the_row_is_answered(self):
        self.verdicts = {"muse-code": "accept", "opencode": "reject", "kiro-x": "accept"}
        row = taskqueue.add(self.root, "decision", "Rename helper two", "Do it.", self.when)
        roles = panel.Roles("claude-build", ("muse-code", "opencode"), False, "kiro-x")
        with mock.patch.object(shadow, "judges_for", lambda *a, **k: roles):
            self.assertEqual(self.slice(), ["answered"], self.out)
        self.assertEqual(queuedecide.count(self.root, row.id), 1)  # the answer bump only
        self.assertTrue(any(panelstep.LINE_TIEBREAK % (row.id, "kiro-x", "muse-code") in x for x in self.out), self.out)
        self.assertFalse(any("recheck" in x and "of 5" in x for x in self.out), self.out)

    def test_the_recheck_line_names_the_cause(self):
        said = []
        acc = panel.Verdict("accept", ("ok",), "x")
        row = SimpleNamespace(id="Q-M0300")
        with tempfile.TemporaryDirectory() as d:
            queuedecide.settle(d, row, acc, None, ("a", "b"), "2026-12-25", said.append)
            queuedecide.settle(d, row, acc, panel.Verdict("reject", ("tests_missing",), "y"), ("a", "b"), "2026-12-25", said.append)
        self.assertEqual(said, [queuedecide.LINE_RECHECK_SILENT % ("Q-M0300", 1, 5), queuedecide.LINE_RECHECK_SPLIT % ("Q-M0300", 2, 5)])


class Lines(unittest.TestCase):
    def test_the_headroom_line_does_not_call_a_last_place_a_reserve(self):
        self.assertNotIn("reserve", headroom.LINE_KEPT)

    def test_the_repeat_line_says_why(self):
        line = rolerotation.repeat_line("u-guide", "guide")
        self.assertTrue(line.startswith("Role rotation: u-guide held guide last time and is the only candidate left ("), line)
        self.assertIn("usage limit", line)


if __name__ == "__main__":
    unittest.main()
