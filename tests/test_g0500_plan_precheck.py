"""G-0500: the pre-vote check of a plan, and the reason word of a nameless scope reject.

umwayi reads the tree before the judges are asked. A file it names as holding a name of a task, that the task does not list,
sends the plan back to the guide at once: a plan round, no judge ask. A planted project, a fake guide and fake judges; no Modal run
and no network."""
import tempfile
import unittest
from pathlib import Path

from deploy import shadow
from tests.goal import cmdsupport as cs
from tests.test_g0437_panel_answers_needs_you import RoundCase
from umwayi import goal as gl, goalstate as gs, needsyou, panel, planfiles

DEFS = "def behind_main(x):\n    return x\n\n\ndef origin_main(x):\n    return x\n"


def plan_with(files, text="Change behind_main so it counts the lane."):
    obj = {"tasks": [{"goal": text, "context": ["umwayi/notes.md"], "checks": ["Check one of the piece can be answered pass or fail."],
                      "size": 40, "files": files}]}
    return {"result": "UMWAYI-PLAN", "body": obj}


class UnitTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        for rel, body in (("deploy/panelstep.py", DEFS), ("umwayi/goalloop.py", "def loop_step():\n    pass\n")):
            p = Path(self.dir.name, rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding="utf-8")

    def test_a_defining_file_no_listed_file_covers_is_omitted(self):
        got = planfiles.omitted([("T-01", "Change behind_main and origin_main", ["umwayi/goalloop.py"], [])], root=self.dir.name)
        self.assertEqual(got, [("deploy/panelstep.py", "behind_main"), ("deploy/panelstep.py", "origin_main")][:1])
        self.assertEqual(planfiles.omitted_line(got), "Add these files to Files, or remove the word behind_main from the checks: deploy/panelstep.py")

    def test_a_listed_or_context_file_covers_it_and_a_test_file_is_never_asked_for(self):
        for files, context in ((["deploy/panelstep.py"], []), (["umwayi/goalloop.py"], ["deploy/panelstep.py"])):
            self.assertEqual(planfiles.omitted([("T-01", "Change behind_main", files, context)], root=self.dir.name), [])
        self.assertTrue(planfiles.task_made("tests/test_x.py") and planfiles.task_made("docs-parts/status-log/G-1-T-01.md"))
        self.assertEqual(planfiles.omitted([("T-01", "Change behind_main", ["umwayi/goalloop.py"], [])], names={"behind_main": {"tests/test_a.py"}}), [])

    def test_nothing_to_read_gives_nothing(self):
        self.assertEqual(planfiles.omitted([("T-01", "Change behind_main", [], [])], root="/nonexistent-g0500"), [])
        self.assertEqual(planfiles.omitted_line([]), "")


class PlainPhraseTests(unittest.TestCase):
    """G-0540: the plan of Modal run e2e17 (G-M0059, G-M0060). `helper text` in a check sentence is not the name `helper_text`."""
    TEXT = ("Add a gap row note for fix_cap. Check 6: A test shows that the body holds only fixed words and numbers and no helper text "
            "from the event log. The reason word and the row title stay as they are.")
    FILES = ["umwayi/gapfeed.py", "tests/test_gapfeed_fix_cap_detail.py", "tests/test_g0495_gap_feed.py", "docs-parts/status-log/x.md"]
    CONTEXT = ["umwayi/gapfeed.py", "umwayi/goalfix.py", "tests/test_g0495_gap_feed.py", "tests/test_panel_approves.py"]
    NAMES = {"helper_text": {"deploy/container.py"}, "reason_word": {"umwayi/roundloop.py"}, "row_title": {"umwayi/goalstate.py", "umwayi/scan.py"},
             "gapfeedtool": {"umwayi/gaptool.py"}, "fix_cap": {"umwayi/gapfeed.py"}}

    def test_a_plain_phrase_is_no_code_name(self):
        self.assertEqual(planfiles.omitted([("T-01", self.TEXT, self.FILES, self.CONTEXT)], names=self.NAMES), [])
        self.assertEqual(planfiles.faults(".", [("T-01", self.TEXT, self.FILES, self.CONTEXT)], names=self.NAMES), {})

    def test_a_real_identifier_is_still_matched_in_every_written_form(self):
        for text in ("Change helper_text now.", "Change `helper_text` now.", "Change deploy.helper_text now.", "Change HelperText now."):
            names = {"helper_text": {"deploy/container.py"}, "helpertext": {"deploy/container.py"}}
            got = planfiles.omitted([("T-01", text, ["umwayi/gapfeed.py"], [])], names=names)
            self.assertEqual(len(got), 1, text)
            self.assertEqual(got[0][0], "deploy/container.py")

    def test_the_fixed_sentence_names_the_paths_and_the_name(self):
        self.assertEqual(planfiles.omitted_line([("deploy/container.py", "helper_text"), ("umwayi/scan.py", "row_title")]),
                         "Add these files to Files, or remove the word helper_text, row_title from the checks: deploy/container.py, umwayi/scan.py")
        self.assertEqual(needsyou._omitted_text(["deploy/container.py (helper_text)"]),
                         "Add these files to Files, or remove the word helper_text from the checks: deploy/container.py")


class ReasonWordTests(unittest.TestCase):
    def test_a_nameless_scope_reject_is_scope_no_file_and_the_codes_stay(self):
        roles = panel.Roles("b", ("j1", "j2"))
        lines = {"j1": panel.Verdict("reject", ("scope",), "too broad"), "j2": panel.Verdict("reject", ("scope",), "also too broad")}
        out = shadow.rescope([lines["j1"], lines["j2"]], roles.judges, ["umwayi/evil.py"], ["umwayi/piece1.py"], lambda j: lines[j])
        self.assertEqual([v.codes for v in out], [("unclear",), ("unclear",)])
        self.assertEqual(needsyou.reason_counts(*out), {"scope_no_file": 2})
        self.assertEqual(needsyou.reason_counts(panel.Verdict("reject", ("unclear",), "x")), {"unclear": 1})
        self.assertEqual(needsyou.reason_counts(panel.Verdict("reject", ("scope",), "x")), {"scope": 1})


class PrecheckTests(RoundCase):
    def setUp(self):
        super().setUp()
        Path(self.root, "umwayi").mkdir(exist_ok=True)
        Path(self.root, "umwayi/other.py").write_text(DEFS, encoding="utf-8")
        self.asked = []
        run = self.judge

        def judge(root, agent, prompt):
            self.asked.append(agent)
            return run(root, agent, prompt)
        self.judge = judge

    def make(self, files):
        from umwayi import taskqueue
        if not hasattr(self, "_row"):
            self._row = taskqueue.add(self.root, "task", "Make the thing small", "Read it.", self.when).id
        text = gl._next_text(gl.make_ctx(self.root, out=lambda s: None))
        code = self.call("start", text, "claude-guide", 20, scripts=[{"steps": [plan_with(files)], "spend": 5}])
        self.assertEqual(code, 0, self.err)
        return gs.list_goals(self.root)[-1]

    def stop(self, goal):
        gs.stop_goal(self.root, goal, "owner", when=self.when, now=int(self.clock()))

    def test_a_missing_file_sends_the_plan_back_with_no_judge_ask(self):
        goal = self.make(["umwayi/piece1.py", "umwayi/notes.md"])
        self.assertEqual(self.vote(goal), "replan", self.out)
        self.assertEqual(self.asked, [], "no judge was asked")
        self.assertTrue(self.said(f"Plan check: goal {goal} missing files, made again without a vote"), self.out)
        self.assertTrue(self.said(f"Plan round 1 of 6 for goal {goal}: judges refused (reasons: files_omitted 1)"), self.out)
        g = gs.read_goal(self.root, goal)
        self.assertEqual(g[gs.ROUNDS_KEY], 1)
        self.assertEqual(g[gs.REASONS_KEY]["files"], ["umwayi/other.py (behind_main)"])
        self.stop(goal)
        text = gl._next_text(gl.make_ctx(self.root, out=lambda s: None))
        self.assertIn("Add these files to Files, or remove the word behind_main from the checks: umwayi/other.py", text)
        self.assertEqual(needsyou.replan_round(text), 2)

    def test_a_plan_that_lists_the_file_goes_to_the_judges(self):
        goal = self.make(["umwayi/piece1.py", "umwayi/notes.md", "umwayi/other.py"])
        self.vote(goal)
        self.assertTrue(self.asked, "the judges were asked")
        self.assertFalse(self.said("Plan check:"), self.out)

    def test_after_two_rounds_for_the_same_files_the_vote_goes_ahead(self):
        for n in (1, 2):
            goal = self.make(["umwayi/piece1.py", "umwayi/notes.md"])
            self.assertEqual(self.vote(goal), "replan", (n, self.out))
            self.stop(goal)
        self.assertEqual(self.asked, [])
        goal = self.make(["umwayi/piece1.py", "umwayi/notes.md"])
        self.vote(goal)
        self.assertTrue(self.asked, "the third plan with the same files is voted on")
        self.assertEqual(self.out.count(needsyou.LINE_PRECHECK % goal), 0)


if __name__ == "__main__":
    unittest.main()
