"""G-0392 (Q-1131, Q-1145; owner, 2026-12-21: the panel takes a revote when a judge is silent or hits a usage limit).

The plan vote and the answer vote asked each judge once, and a judge with no verdict line sent the plan to the owner at
once. Now a silent judge is seated out for the next member of the panel list of another platform, and the two judges
vote again, once. Only the platforms that resume a session may be called in. The judges here are made up."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import panelstep, shadow
from umwayi import panel, routeplatform

TABLE = (("claude", "claude-code"), ("muse", "muse"), ("opencode", "opencode"), ("copilot", "copilot"), ("droid", "droid"),
         ("kiro", "kiro"), ("codex", "codex"))
BUILDER = "claude-guide"


def fake_platforms(root, names):
    return [next((p for start, p in TABLE if str(n).startswith(start)), None) for n in names]


def reply(nonce, verdict="accept", codes=("ok",)):
    return f"{panel.TAG} {nonce} " + json.dumps({"verdict": verdict, "codes": list(codes), "line": "fine"})


class Case(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        self.out, self.asked, self.owner = [], [], []
        self.silent = set()
        self.judges = ("muse-code", "opencode")
        for p in (mock.patch.object(shadow, "platforms_of", fake_platforms),
                  mock.patch.object(shadow, "writers_of", lambda root, names: set()),
                  mock.patch.object(shadow, "judges_for", lambda b, names, seed, key, root=None: panel.Roles(b, self.judges)),
                  mock.patch.object(shadow, "log_vote", lambda *a, **k: None),
                  mock.patch.object(panelstep, "_ask", lambda *a, **k: True),
                  mock.patch.object(panelstep, "_task_plan_files", lambda *a, **k: []),
                  mock.patch.object(panelstep, "_plan_owner", self.plan_owner)):
            p.start()
            self.addCleanup(p.stop)

    def plan_owner(self, root, goal, roles, first, second, round_n, why, sentence, when, out, environ, post, result):
        self.owner.append((why, roles.judges))
        return "owner"

    def run_judge(self, root, agent, prompt):
        self.asked.append(agent)
        if agent in self.silent:
            return ""
        return reply(prompt.rsplit("Nonce: ", 1)[1].strip())

    def plan(self, names):
        return panelstep.plan(self.root, "G-9001", BUILDER, names, run=self.run_judge, out=self.out.append, seed="ab" * 16)

    def answer(self, names):
        return panelstep.answer(self.root, "G-9001", "T-01", BUILDER, names, run=self.run_judge, out=self.out.append,
                                seed="ab" * 16)

    def said(self, text):
        return any(text in line for line in self.out)


class PlanRevoteTests(Case):
    def test_a_silent_judge_is_seated_out_and_the_two_judges_vote_again(self):
        self.silent = {"opencode"}
        self.plan([BUILDER, "muse-code", "opencode", "copilot-judge"])
        self.assertEqual(self.asked, ["muse-code", "opencode", "copilot-judge"])  # G-0640: muse-code gave a verdict for this same input, so the revote takes it from the slice cache and asks only the judge that sits in
        self.assertTrue(self.said("Panel revote: judge opencode was silent; copilot-judge sits in for it (round 2 of the plan vote)."))
        self.assertEqual([why for why, _ in self.owner], ["needs_person"])  # the revote settled: it does not end as judge_silent

    def test_no_spare_member_keeps_today_and_says_so(self):
        self.silent = {"opencode"}
        self.assertEqual(self.plan([BUILDER, "muse-code", "opencode"]), "owner")
        self.assertEqual(self.asked, ["muse-code", "opencode"])  # nobody was asked again
        self.assertEqual(self.owner[0][0], "judge_silent")
        self.assertTrue(self.said("Panel revote: no judge of another platform can sit in; the owner decides."))

    def test_only_a_platform_that_resumes_a_session_may_sit_in(self):
        self.silent = {"opencode"}
        for spare in ("kiro-spare", "hermes-spare"):  # G-0398: codex resumes now; kiro and hermes (no read only word) do not sit in
            self.out.clear(), self.asked.clear(), self.owner.clear()
            self.root = tempfile.mkdtemp()  # G-0640: a new root, so no verdict of the loop before is served from the slice cache
            self.addCleanup(lambda r=self.root: __import__("shutil").rmtree(r, ignore_errors=True))
            self.assertEqual(self.plan([BUILDER, "muse-code", "opencode", spare]), "owner")
            self.assertEqual(self.asked, ["muse-code", "opencode"])
            self.assertEqual(self.owner[0][0], "judge_silent")
        for spare, platform in (("droid-spare", "droid"), ("copilot-spare", "copilot")):
            self.assertIn(platform, shadow.JUDGE_RESUME_PLATFORMS)
            self.out.clear(), self.asked.clear(), self.owner.clear()
            self.root = tempfile.mkdtemp()  # G-0640: a new root, so no verdict of the loop before is served from the slice cache
            self.addCleanup(lambda r=self.root: __import__("shutil").rmtree(r, ignore_errors=True))
            self.plan([BUILDER, "muse-code", "opencode", spare])
            self.assertEqual(self.asked[-1], spare)

    def test_the_constant_names_the_platforms_that_resume(self):
        self.assertEqual(shadow.JUDGE_RESUME_PLATFORMS,
                         ("claude-code", "muse", "opencode", "copilot", "droid", "codex", "antigravity", "vibe") + tuple(routeplatform.FAMILY_HELPERS))  # G-0398 (Q-1164); G-0632: the Bedrock model families resume too

    def test_a_revote_that_is_silent_again_ends_as_judge_silent_and_is_the_only_one(self):
        self.silent = {"opencode", "copilot-judge"}
        self.assertEqual(self.plan([BUILDER, "muse-code", "opencode", "copilot-judge"]), "owner")
        self.assertEqual(len(self.asked), 3)  # one vote of two asks and one revote of one ask (muse-code is served from the slice cache, G-0640), never a third
        self.assertEqual(self.owner[0][0], "judge_silent")
        self.assertEqual(self.owner[0][1], ("muse-code", "copilot-judge"))  # the row names the judges that voted last

    def test_two_judges_that_accept_are_not_asked_again(self):
        self.plan([BUILDER, "muse-code", "opencode", "copilot-judge"])
        self.assertEqual(self.asked, ["muse-code", "opencode"])
        self.assertFalse(self.said("Panel revote"))

    def test_both_judges_silent_are_both_seated_out_when_two_can_sit_in(self):
        self.silent = {"muse-code", "opencode"}
        self.plan([BUILDER, "muse-code", "opencode", "copilot-judge", "droid-judge"])
        self.assertEqual(sum(1 for line in self.out if line.startswith("Panel revote: judge")), 2)
        self.assertEqual(len(self.asked), 4)


class AnswerRevoteTests(Case):
    def test_the_answer_vote_takes_the_same_revote(self):
        self.silent = {"opencode"}
        self.assertEqual(self.answer([BUILDER, "muse-code", "opencode", "copilot-judge"]), "yes")
        self.assertEqual(self.asked, ["muse-code", "opencode", "copilot-judge"])  # G-0640: muse-code gave a verdict for this same input, so the revote takes it from the slice cache and asks only the judge that sits in
        self.assertTrue(self.said("(round 2 of the answer vote)"))

    def test_the_answer_vote_without_a_spare_goes_to_the_owner(self):
        self.silent = {"opencode"}
        self.assertEqual(self.answer([BUILDER, "muse-code", "opencode"]), "owner")
        self.assertEqual(self.asked, ["muse-code", "opencode"])


class MergeStepIsUnchangedTests(unittest.TestCase):
    def test_the_merge_step_still_reseats_with_the_same_function(self):
        with mock.patch.object(shadow, "platforms_of", fake_platforms), \
                mock.patch.object(shadow, "writers_of", lambda root, names: set()):
            roles = panel.Roles(BUILDER, ("muse-code", "opencode"))
            names = [BUILDER, "muse-code", "opencode", "copilot-judge"]
            self.assertEqual(shadow.reseat_next("r", BUILDER, names, roles, "opencode"), "copilot-judge")
            self.assertEqual(shadow._reseated("r", BUILDER, names, roles, ["opencode"]).judges, ("muse-code", "copilot-judge"))
            self.assertIsNone(shadow.reseat_next("r", BUILDER, [BUILDER, "muse-code", "opencode", "kiro-spare"], roles, "opencode"))

    def test_the_merge_step_does_not_call_the_plan_revote(self):
        source = Path(panelstep.__file__).read_text(encoding="utf-8")
        self.assertEqual(source.count("_revote("), 5)  # its definition and the calls in plan, answer, queue_decisions (G-0441) and the split rechecks (G-0446) only; never the merge step


if __name__ == "__main__":
    unittest.main()
