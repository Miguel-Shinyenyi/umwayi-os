"""G-0658 (completion pass on G-0657): research must not stall a plan. A plan whose goal text shares no word with a stored topic
collects research for THAT topic before it is refused; the search helpers are agent NAMES of the roster (a platform word is no name);
a merge judge and an answer vote carry the same Sources check as a plan vote. Fakes only: no network, no subprocess."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import researchstep
from umwayi import goalrun, research

TODAY = "2026-12-25"
GOAL_TEXT = "Pin the shard report upload step so artifacts are overwritten"
LINE = json.dumps({"url": "https://example.org/artifacts", "excerpt": "An upload step with overwrite replaces the old artifact."})
ON = {"UMWAYI_RESEARCH": "1"}


def agent(name, platform, writes=False):
    return SimpleNamespace(name=name, platform=platform, writes=writes)


ROSTER = [agent("u-guide", "claude-code"), agent("u-muse", "muse"), agent("u-opencode", "opencode"), agent("u-codex-build", "codex", True),
          agent("u-codex", "codex"), agent("u-droid", "droid")]


def planrun(root, run):
    me = SimpleNamespace(root=Path(root), g={"text": GOAL_TEXT}, env=SimpleNamespace(when=lambda: TODAY), goal="G-1", packets=["x"],
                         say=lambda _l: None, research_run=run, research_names=["u-guide"])
    me.research_topic = lambda: goalrun._Run.research_topic(me)
    me.ensure_research = lambda: goalrun._Run.ensure_research(me)
    return me


class SearchNames(unittest.TestCase):
    def test_the_search_helpers_are_roster_names_by_platform_and_never_a_writer(self):
        got = research.search_agents(ROSTER)
        self.assertEqual(got, ["u-codex", "u-guide"])  # G-0670h: codex first  # e2e30: SEARCH_AGENTS held platform words, which no roster has as a name
        self.assertNotIn("claude-code", got)
        self.assertNotIn("u-muse", got)  # a Muse run cannot reach the web (agents.yaml comment)
        self.assertEqual(research.search_agents([]), [])


class PlanCollects(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # an old item for ANOTHER topic: before G-0658 the plan was refused (no shared word) and nothing collected for its own topic
        research.append(self.tmp.name, "queue scheduling for coding agents", "https://example.org/q", "A queue.", "test", TODAY)
        self.asked = []

    def run_fake(self, root, agent, prompt):
        self.asked.append(prompt)
        return LINE

    def test_a_plan_with_no_matching_item_collects_for_its_own_topic_then_passes_with_the_new_ids(self):
        me = planrun(self.tmp.name, self.run_fake)
        with mock.patch.dict(os.environ, ON):
            self.assertEqual(research.matching(self.tmp.name, GOAL_TEXT), [])
            first = goalrun._PlanRun.research_word(me, json.dumps({"tasks": []}))
            self.assertEqual(first, "no_research")  # no Sources line is still refused, but only after the collection ran
            self.assertEqual(len(self.asked), 1)
            self.assertIn("shard report", self.asked[0])
            ids = [i["id"] for i in research.matching(self.tmp.name, GOAL_TEXT)]
            self.assertEqual(ids, ["R-0002"])
            me.packets = ["x"]
            self.assertIsNone(goalrun._PlanRun.research_word(me, json.dumps({"tasks": [], "sources": "Sources: R-0002"})))
            self.assertEqual(len(self.asked), 1)  # a fresh match: no second collection

    def test_the_plan_prompt_block_is_made_after_the_collection(self):
        me = planrun(self.tmp.name, self.run_fake)
        me.research_text = lambda: goalrun._PlanRun.research_text(me)
        with mock.patch.dict(os.environ, ON):
            text = goalrun._PlanRun.research_text(me)
        self.assertIn("R-0002", text)
        self.assertIn("Sources:", text)

    def test_nothing_found_says_none_possible_and_does_not_collect_again_today(self):
        me = planrun(self.tmp.name, lambda *a: "")
        with mock.patch.dict(os.environ, ON):
            self.assertEqual(goalrun._PlanRun.research_word(me, json.dumps({"tasks": []})), "no_research")
            me.packets = ["x"]
            ok = json.dumps({"tasks": [], "sources": "Sources: none possible, because no helper with web search was ready"})
            self.assertIsNone(goalrun._PlanRun.research_word(me, ok))
            calls = []
            me.research_run = lambda *a: calls.append(a) or ""
            me.packets = ["x"]
            goalrun._PlanRun.research_word(me, json.dumps({"tasks": []}))
            self.assertEqual(calls, [])  # one try per topic per day, so a slice does not ask a helper on every plan

    def test_the_check_off_collects_nothing(self):
        calls = []
        me = planrun(self.tmp.name, lambda *a: calls.append(a) or LINE)
        with mock.patch.dict(os.environ, {"UMWAYI_RESEARCH": "0"}):
            self.assertIsNone(goalrun._PlanRun.research_word(me, json.dumps({"tasks": []})))
        self.assertEqual(calls, [])


class StepUsesNames(unittest.TestCase):
    def test_ensure_asks_the_roster_names_not_platform_words(self):
        seen = []
        with tempfile.TemporaryDirectory() as tmp:
            def run(root, name, prompt):
                seen.append(name)
                return LINE
            with mock.patch("umwayi.agents.load", lambda root, given=None: ROSTER):
                self.assertTrue(researchstep.ensure(tmp, GOAL_TEXT, TODAY, run=run, out=lambda _l: None, environ=ON))
        self.assertEqual(seen, ["u-codex"])


if __name__ == "__main__":
    unittest.main()
