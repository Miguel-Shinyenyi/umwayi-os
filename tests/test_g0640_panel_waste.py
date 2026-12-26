"""G-0640 (R8, Modal run e2e29): the panel asked the same judges again on an identical plan and got the same verdict (G-M0114: 13 asks, 5
rejects of u-opencode on scope), a judge without the main goal ruled on `scope`, the verdict line did not say what it was on, `has context
yes, code map yes` was said for every vote, and the ask count of the vote line was not explained. Real `_vote_text`, `JudgeLog` and
`judgecache` in a temporary root; the only stand ins are the judge run and the context facts. Method copied from the Kubernetes API server
(an admission request is identified by its object and resourceVersion, and a decided version is not decided again) and from ensemble voting
with an early stop (stop asking once the outcome cannot change)."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import judgecache, judgelog, judgeslice, panelstep, shadow
from umwayi import needsyou, panel

PLAN = "the plan of goal G-M0114"
CTX = "Panel: judge %s has context yes, code map yes, main goal %s."


def verdict_line(prompt, verdict, codes):
    nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
    return f"{panel.TAG} {nonce} " + json.dumps({"verdict": verdict, "codes": list(codes), "line": "x"})


class Base(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.root = Path(self._dir.name)
        self.calls, self.said, self.answers = [], [], {}
        self.withheld = set()
        self.counter = iter(range(10 ** 6))

        def facts(root, agent, cache):
            w = agent in self.withheld
            return ("data" + ("\n" + shadow.MAIN_GOAL_WITHHELD if w else ""), CTX % (agent, "withheld" if w else "yes"))
        p = mock.patch.object(shadow, "context_facts", facts)
        p.start()
        self.addCleanup(p.stop)

    def run_judge(self, root, agent, prompt):
        self.calls.append(agent)
        verdict, codes = self.answers.get(agent, ("accept", ("ok",)))
        return verdict_line(prompt, verdict, codes)

    def vote(self, data="the plan text", note="", subject=PLAN, judges=("a", "b")):
        roles = SimpleNamespace(judges=judges)
        return panelstep._vote_text(self.root, subject, "Should this plan be approved?", roles, self.run_judge,
                                    nonce=lambda: "%016x" % next(self.counter), data=data, out=self.said.append, note=note)


class SameInputIsNotAskedTwice(Base):
    def test_a_second_vote_on_the_same_plan_runs_no_judge(self):
        self.answers = {"a": ("reject", ("scope",)), "b": ("accept", ("ok",))}
        first = self.vote()
        self.assertEqual(self.calls, ["a", "b", "a"])  # a split: round 2 asks only the rejecting judge again; b accepted this plan and is not asked again (G-0674a, F4, B8)
        n = len(self.calls)
        again = self.vote()
        self.assertEqual(len(self.calls), n, "no new judge run for the same input")
        self.assertEqual([(v.verdict, v.codes) for v in again[:2]], [(v.verdict, v.codes) for v in first[:2]])
        self.assertTrue(any("is not asked again on the plan of goal G-M0114" in x for x in self.said), self.said)

    def test_a_changed_plan_is_asked_again(self):
        self.vote(data="plan one")
        n = len(self.calls)
        self.vote(data="plan two")
        self.assertEqual(len(self.calls), 2 * n)

    def test_the_cache_is_off_without_it_the_same_vote_costs_every_time(self):  # the fault, as it ran in e2e29
        with mock.patch.object(judgecache, "get", lambda root, k: None):
            self.vote()
            self.vote()
        self.assertEqual(self.calls, ["a", "b", "a", "b"])

    def test_a_new_slice_asks_again(self):
        judgeslice.begin(self.root, "slice-1")
        self.vote()
        judgeslice.begin(self.root, "slice-2")
        self.vote()
        self.assertEqual(self.calls, ["a", "b", "a", "b"])

    def test_a_judge_that_gave_no_verdict_is_not_cached(self):
        with mock.patch.object(self, "run_judge", lambda root, agent, prompt: (self.calls.append(agent), "")[1]):
            self.vote()
            n = len(self.calls)
            self.vote()
        self.assertGreater(len(self.calls), n)

    def test_the_note_of_a_recheck_is_part_of_the_input(self):
        # G-0674a (F4, B8): changed on purpose. A judge that ACCEPTED the same plan is not asked again because a recheck note was added; a
        # judge that rejected is (see tests/test_g0674a_panel.py). A reject is still asked again with the note.
        self.answers = {"a": ("reject", ("scope",)), "b": ("accept", ("ok",))}
        self.vote()
        n = len(self.calls)
        self.vote(note="The last vote of this plan split.")
        self.assertGreater(len(self.calls), n)
        self.assertIn("a", self.calls[n:])
        self.assertNotIn("b", self.calls[n:], "the accepting judge is not asked again")

    def test_the_context_line_is_said_once_per_slice_per_judge(self):
        self.vote(data="plan one")
        self.vote(data="plan two")
        for who in ("a", "b"):
            self.assertEqual(len([x for x in self.said if x == CTX % (who, "yes")]), 1, self.said)


class UninformedJudge(Base):
    def test_a_judge_without_the_main_goal_does_not_rule_on_scope(self):
        self.withheld = {"a"}
        self.answers = {"a": ("reject", ("scope",)), "b": ("accept", ("ok",))}
        first, second, round_n = self.vote()
        self.assertEqual((first.verdict, second.verdict, round_n), ("accept", "accept", 1))
        self.assertEqual(self.calls, ["a", "b"], "no second round, no re-ask")
        self.assertEqual(panel.decide(first, second, round_n)[0], panel.MERGE)
        line = [x for x in self.said if "is not given the main goal" in x]
        self.assertEqual(line, ["Panel: judge a is not given the main goal, so its reject (scope) on %s does not count; the verdict of judge b stands for "
                                "both. The data rule is not loosened." % PLAN])

    def test_not_the_goal_counts_for_nothing_too(self):
        self.withheld = {"b"}
        self.answers = {"a": ("accept", ("ok",)), "b": ("reject", ("not_the_goal",))}
        first, second, _n = self.vote()
        self.assertEqual((first.verdict, second.verdict), ("accept", "accept"))

    def test_another_reason_of_the_same_judge_still_counts(self):
        self.withheld = {"a"}
        self.answers = {"a": ("reject", ("scope", "tests_missing")), "b": ("accept", ("ok",))}
        first, second, _n = self.vote()
        self.assertEqual(first.verdict, "reject")
        self.assertEqual(self.calls[:2], ["a", "b"])
        self.assertGreater(len(self.calls), 2)

    def test_a_judge_that_has_the_goal_keeps_its_scope_reject(self):
        self.answers = {"a": ("reject", ("scope",)), "b": ("accept", ("ok",))}
        first, _second, _n = self.vote()
        self.assertEqual(first.verdict, "reject")

    def test_two_withheld_judges_change_nothing(self):
        self.withheld = {"a", "b"}
        self.answers = {"a": ("reject", ("scope",)), "b": ("accept", ("ok",))}
        first, _second, _n = self.vote()
        self.assertEqual(first.verdict, "reject")

    def test_the_main_goal_is_never_added_to_a_withheld_judge(self):
        self.withheld = {"a"}
        prompts = []
        self.run_judge = lambda root, agent, prompt: (prompts.append((agent, prompt)), verdict_line(prompt, "accept", ("ok",)))[1]
        self.vote()
        self.assertIn(shadow.MAIN_GOAL_WITHHELD, dict(prompts)["a"])
        self.assertNotIn(shadow.MAIN_GOAL_WITHHELD, dict(prompts)["b"])


class VerdictLines(unittest.TestCase):
    def test_the_verdict_line_says_what_it_is_on(self):
        lines = []
        log = judgelog.JudgeLog(lines.append, inner=lambda r, a, p: verdict_line(p, "reject", ("scope",)), clock=lambda: 1.0)
        prompt = "You are a judge. Use no tool. Subject: the plan of goal G-M0114.\nNonce: " + "ab" * 8
        log.run("/r", "u-opencode", prompt)
        self.assertEqual(lines, ["Panel judge u-opencode: answered with a verdict (reject, scope) on the plan of goal G-M0114. It gave no reason."])  # G-0686d (R3-12): a reject says whether a reason was given

    def test_a_pull_request_judge_names_the_pull_request(self):
        self.assertEqual(judgelog._subject_of("You are a judge of pull request #563 of this repository."), "pull request #563")
        self.assertEqual(judgelog._subject_of("a repair prompt"), "")


class AskCountExplained(Base):
    def test_the_vote_line_says_who_was_asked_and_how_many_runs_the_slice_had(self):
        log = judgelog.JudgeLog(self.said.append, inner=self.run_judge, clock=lambda: 1.0)
        self.answers = {"a": ("reject", ("scope",)), "b": ("accept", ("ok",))}
        roles = SimpleNamespace(judges=("a", "b"))
        panelstep._vote_text(self.root, PLAN, "q", roles, log.run, nonce=lambda: "%016x" % next(self.counter), data="p", out=self.said.append)
        log.summary("goal G-M0114")
        last = self.said[-1]
        self.assertEqual(last, "Panel vote of goal G-M0114: a reject (scope), b accept (ok); 3 asks.")
        log2 = judgelog.JudgeLog(self.said.append, inner=self.run_judge, clock=lambda: 1.0)  # the same plan again: no run, only a reuse line
        panelstep._vote_text(self.root, PLAN, "q", roles, log2.run, nonce=lambda: "%016x" % next(self.counter), data="p", out=self.said.append)
        self.assertIn("is not asked again on the plan of goal G-M0114", self.said[-1])
        log3 = judgelog.JudgeLog(self.said.append, inner=self.run_judge, clock=lambda: 1.0)  # the plan changed: 3 new asks, 6 in the slice
        panelstep._vote_text(self.root, PLAN, "q", roles, log3.run, nonce=lambda: "%016x" % next(self.counter), data="p2", out=self.said.append)
        log3.summary("goal G-M0114")
        self.assertEqual(self.said[-1], "Panel vote of goal G-M0114: a reject (scope), b accept (ok); 3 asks (6 judge runs on it in this slice, "
                                        "over all its votes and rechecks).")

    def test_a_vote_of_two_asks_keeps_the_old_line(self):
        log = judgelog.JudgeLog(self.said.append, inner=self.run_judge, clock=lambda: 1.0)
        roles = SimpleNamespace(judges=("a", "b"))
        panelstep._vote_text(self.root, PLAN, "q", roles, log.run, nonce=lambda: "%016x" % next(self.counter), data="p", out=self.said.append)
        log.summary("goal G-M0114")
        self.assertEqual(self.said[-1], "Panel vote of goal G-M0114: a accept (ok), b accept (ok); 2 asks.")


class RecheckEarlyStop(Base):
    def test_a_recheck_that_only_repeats_the_last_one_ends_the_rechecks(self):
        split = (panel.Verdict("reject", ("scope",), "x"), panel.Verdict("accept", ("ok",), "x"))
        bumps = iter(range(1, 10))
        asked = []

        def ask(roles, note=""):
            asked.append(note)
            if len(asked) > 1:
                judgecache._REUSED[0] += 2  # the second recheck is served from the cache
            return split[0], split[1], 2
        roles = SimpleNamespace(judges=("a", "b"))
        with mock.patch.object(needsyou, "enabled", lambda e: True), mock.patch.object(needsyou, "plan_recheck_bump", lambda r, g: next(bumps)), \
                mock.patch("deploy.autocount.allowed", lambda *a, **k: True), mock.patch("deploy.autocount.count_one", lambda *a, **k: None), \
                mock.patch.object(needsyou, "split_note", lambda *a: "note"):
            out = []
            res = panelstep._split_rechecks(self.root, "G-M0114", None, "builder", ["a", "b"], roles, split[0], split[1], 1, "owner",
                                            out.append, ask, None, True)
        self.assertEqual(len(asked), 2, "the first recheck asked, the second was a repeat and the loop stopped")
        self.assertEqual(res[4], "owner")
        self.assertTrue(any("gave the same verdicts for the same input" in x for x in out), out)


if __name__ == "__main__":
    unittest.main()
