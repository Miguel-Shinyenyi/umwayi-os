"""G-0705g (FLOW-1): the owner's flow from the panel chat to goal pull requests, three gaps left open by the older flow tests.

1. Q-1402 S1-01: a fixture that STARTS at the chat `agree` (deploy/chatwire.py), writes main-goal.md in the work folder, grows the tree
   from that file, draws goals, and shows the goal of three tasks combines into one pull request per goal. Older tests plant the tree.
2. Q-1405 S1-02: goals are grouped by shared files, and a generated file never counts: two goals that share only `tools/ci_map_table.md`
   build at once, each with its own pull request.
3. Research is mandatory in every grow stage that asks the panel: an answer with no stored `Sources:` is read as no answer in the refine,
   split and judge stages of the back pass, as in the plan and gaps stages (tests/test_g0682b_growresearch.py).

Live lines for the next Modal run (items 1 and 4 of FLOW-1 need a run, not a fixture): `Parallel: goal ... no shared file`, a goal pull
request of 2 or more tasks, `Loop: leaf N ... done`, `Grow: research for module`, `Main goal: N back leaf(s) go through goal creation now`.
Real functions on the planted package of tests/test_g0694f_owner_flow.py; only the helpers are made up."""
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import chatwire, maingoal
from tests import test_g0694f_owner_flow as flow
from tests.test_g0682c_chat import Fake, USER_WORDS
from tests.test_g0705g_stopped_exit import Beside, SplitPanel
from umwayi import goalcombine, goalfiles, goalgrow, goalloop, goaltree, research, taskqueue, treedraw
from umwayi import goalstate as gs

NOW_S = 1_800_000_000
TODAY = chatwire._today(NOW_S)


def plan_with(path, generated="tools/ci_map_table.md"):
    task = {"goal": "Do the piece of work on %s now." % path, "context": [path], "checks": ["The piece can be answered pass or fail."],
            "size": 40, "files": [path, generated]}
    return {"result": "UMWAYI-PLAN", "body": {"tasks": [task]}}


class ChatToCombine(flow.FlowCase):
    def test_the_chat_agree_writes_the_main_goal_and_the_flow_runs_on_from_that_file(self):
        research.append(self.root, chatwire.TOPIC, "https://example.org/elicit", "Confirm requirements with the user first.", "test", TODAY)
        fn = chatwire.make_chat_reply(Fake(goal=flow.DRAFT), self.root, ("a", "b", "c"), lambda n: True, clock=lambda: NOW_S,
                                      environ={}, search_agents=("s1",))
        context = {"project": "P", "goal": None, "outline": {}, "blocked_agents": [], "work_root": str(self.root),
                   "recent": [{"role": "user", "text": USER_WORDS}]}
        self.assertIsNone(fn(context)["goal"])  # the proposal saves nothing
        self.assertFalse((self.root / maingoal.FILE).exists())
        context["recent"] = [{"role": "user", "text": "agree"}]
        done = fn(context)
        self.assertEqual(done["goal"], flow.DRAFT.strip())
        text = (self.root / maingoal.FILE).read_text(encoding="utf-8")
        self.assertEqual(maingoal.current_module(text), "Alpha")  # the module the chat wrote is the one the grow pass reads
        found = goalgrow.grow(self.root, flow.FakePanel(gaps_lines=flow.GAPS), flow.WHEN)
        self.assertEqual((found["stopped"], found["vetted"]), ("", ["1.1", "1.2"]), found)
        drawn = treedraw.run(self.root, now=flow.WHEN)
        self.assertEqual(sorted(r["id"] for r in drawn["rows"]), ["1.1", "1.2"])
        g1 = self.next_goal([flow.three_task_plan()])
        g2 = self.next_goal([flow.one_task_plan(flow.C1)])
        self.assertTrue(goalcombine.pr_per_goal(self.root))  # a project with a main goal combines by default
        self.assertEqual(self.g_approve(g1, goal_budget_uu=300), 0, self.lines())
        self.assertEqual(self.g_approve(g2, goal_budget_uu=100), 0, self.lines())
        self.assertTrue(goalcombine.is_combined(gs.read_goal(self.root, g1)))  # three tasks: ONE pull request for the goal
        self.assertFalse(goalcombine.is_combined(gs.read_goal(self.root, g2)))  # the one task goal stays per task


class GeneratedFilesDoNotGroup(flow.FlowCase):
    def test_two_goals_that_share_only_a_generated_file_build_at_once(self):
        (self.root / "tools").mkdir(exist_ok=True)
        (self.root / "tools" / "ci_map_table.md").write_text("generated\n", encoding="utf-8")
        flow.rs.git(self.root, "add", "tools")
        flow.rs.git(self.root, "commit", "-q", "-m", "a generated file")
        self.grown()
        treedraw.run(self.root, now=flow.WHEN)
        g1 = self.next_goal([plan_with(flow.A1)])
        g2 = self.next_goal([plan_with(flow.C1)])
        self.assertEqual(goalfiles.counted(["pkg/a.py", "tools/ci_map_table.md"]), {"pkg/a.py"})  # the generated file never counts
        for goal in (g1, g2):
            self.assertEqual(self.g_approve(goal, goal_budget_uu=100), 0, self.lines())
        self.route({})
        st = goalloop._State()
        picks = []
        for _lane in range(2):
            picked = goalloop._guarded_pick(flow.ProofCase.ctx(self), st, None, ())
            self.assertIsNotNone(picked, picks)
            picks.append(picked)
            gs.change_state(self.root, picked[0], picked[1], "running", "start", when=self.when, now=self.clock())
        self.assertEqual(sorted(g for g, _t in picks), sorted([g1, g2]))  # both started: no wait for the shared generated file
        self.assertFalse(goalcombine.is_combined(gs.read_goal(self.root, g1)))  # each goal is its own pull request, never one for both

    def test_a_real_shared_file_does_count_as_an_overlap(self):
        a = goalfiles.counted(["pkg/a.py", "tools/ci_map_table.md"])
        b = goalfiles.counted(["pkg/a.py", "tools/ci_shards.json"])
        self.assertEqual(goalfiles.overlap(a, b), ["pkg/a.py"])  # the pair waits; only the generated files are left out


class ResearchRefusedInEveryBackStage(Beside):
    def refused(self, panel, role):
        env = {"UMWAYI_RESEARCH": "1"}
        research.append(self.root, "Alpha: the base module", "https://example.org/base", "A base module comes first.", "test", flow.WHEN)
        with mock.patch.dict(os.environ, env):
            return goalgrow.grow(self.root, panel, "2026-12-27", back_only=True, environ=env)

    def test_a_refine_answer_with_no_sources_is_no_answer(self):
        self.back_beside_queued("owner")
        found = self.refused(SplitPanel(refine="Title: A smaller step\nAim: Change only the first function."), "refine")
        self.assertGreaterEqual(found["research"]["refused"], 1, found)
        self.assertEqual(found["refined"], {"1.1": "same"})  # the refined text was not taken
        node = goaltree.node(goaltree.read(self.root), "1.1")
        self.assertTrue(node is None or node["title"] == "Base work")  # never the refined text

    def test_a_split_answer_with_no_sources_splits_nothing(self):
        self.back_beside_queued("owner")
        found = self.refused(SplitPanel(refine="no idea"), "split")
        self.assertGreaterEqual(found["research"]["refused"], 1, found)
        self.assertEqual([n["id"] for n in goaltree.read(self.root)["nodes"] if n["parent"] == "1.1"], [])

    def test_a_judge_answer_with_no_sources_keeps_no_leaf(self):
        self.back_beside_queued("owner")
        found = self.refused(SplitPanel(), "judge")
        self.assertEqual(found["vote"]["kept"], [], found)
        self.assertIsNone(goaltree.node(goaltree.read(self.root), "1.1"))  # no verdict: the leaf is dropped as for any refused leaf


if __name__ == "__main__":
    unittest.main()
