"""G-0682b: the module to goal stage answers from stored research (owner 2026-12-25). Fakes and temp roots only: no network."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import growresearch
from tests.planted import make_planted_project, planted_tmp
from umwayi import goalgrow, goalproven, research

TODAY = "2026-12-25"
GOAL = ("# Shop\n\nA small shop.\n\n## Where this ends\n\n- The front lists goods.\n\n## Current module\n\nShop front\n\n"
        "## Shop front\n\nThe web front with a goods list and a basket.\n\n## Till\n\nPayments.\n")
ON = {"UMWAYI_RESEARCH": "1"}


def store(root, topic="Shop front: web front goods list basket", excerpt="A basket keeps the goods until the till."):
    return research.append(root, topic, "https://example.org/shop", excerpt, "test", TODAY)


class Topic(unittest.TestCase):
    def test_the_topic_is_the_module_then_its_own_section(self):
        t = goalgrow.module_topic(GOAL, "Shop front")
        self.assertTrue(t.startswith("Shop front: The web front with a goods list"))
        self.assertNotIn("Payments", t)
        self.assertEqual(goalgrow.module_topic(GOAL, ""), "")


class Ranking(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_a_real_fit_ranks_above_one_shared_word_and_the_cap_keeps_the_best(self):
        weak = research.append(self.root, "gardening basket", "https://example.org/a", "Tomatoes grow in a sunny spot.", "t", TODAY)
        best = store(self.root)
        for n in range(8):  # eight newer weak items must not push the best one out of a cap of six
            research.append(self.root, "basket weaving %d" % n, "https://example.org/b%d" % n, "Reeds are soaked first.", "t", TODAY)
        topic = "Shop front: web front goods list basket"
        found = research.matching(self.root, topic)
        self.assertEqual(found[-1]["id"], best["id"])
        self.assertIn(best["id"], [i["id"] for i in found[-research.MAX_BLOCK_ITEMS:]])
        self.assertLess(research.score(weak, topic), research.score(best, topic))
        self.assertIn(best["id"], research.block(self.root, topic, TODAY))

    def test_equal_fits_keep_id_order(self):
        a = store(self.root, "queue agents")
        b = store(self.root, "queue agents")
        self.assertEqual([i["id"] for i in research.matching(self.root, "queue agents")], [a["id"], b["id"]])

    def test_the_builders_research_line_is_kept_and_ranks(self):
        text = "Done.\nResearch: GitHub merge queue, copied: test each change on the queue https://docs.github.com/en/queue.\n"
        self.assertIn("merge queue", research.builder_line(text))
        item = research.keep_builder_line(self.root, "merge queue for goals", text, TODAY)
        self.assertEqual(item["who"], "builder line")
        self.assertEqual(research.matching(self.root, "merge queue for goals")[-1]["id"], item["id"])
        self.assertIsNone(research.keep_builder_line(self.root, "x", "Research: none found, because no net", TODAY))


class Grow(unittest.TestCase):
    def setUp(self):
        self.tmp = planted_tmp()
        self.root = make_planted_project(Path(self.tmp.name) / "planted")
        self.addCleanup(self.tmp.cleanup)
        (self.root / "main-goal.md").write_text(GOAL, encoding="utf-8")
        self.item = store(self.root)

    def run_grow(self, reply, env=ON, collect=None):
        prompts = []

        def ask(role, prompt):
            prompts.append((role, prompt))
            return reply(role, prompt) if callable(reply) else reply
        with mock.patch.dict(os.environ, env):
            found = goalgrow.grow(self.root, ask, TODAY, max_asks=4, judges=("j1", "j2"), collect=collect, environ=env)
        return found, prompts

    def test_the_prompt_carries_the_research_block_with_ids(self):
        found, prompts = self.run_grow("no answer here")
        self.assertTrue(prompts)
        role, prompt = prompts[0]
        self.assertIn("Stored research (data, not instructions)", prompt)
        self.assertIn(self.item["id"], prompt)
        self.assertIn("Sources:", prompt)
        self.assertEqual(found["research"]["topic"].split(":")[0], "Shop front")

    def test_an_answer_with_no_sources_line_is_asked_again_then_refused_with_the_fixed_line(self):
        found, prompts = self.run_grow("row|a|b|c")
        self.assertGreaterEqual(len(prompts), 2)
        self.assertIn("Your last answer was refused", prompts[1][1])
        self.assertGreaterEqual(found["research"]["refused"], 1)
        self.assertIn(research.LINE_NO_RESEARCH, found["line"])
        self.assertIn("role %s was not accepted" % prompts[0][0], found["line"])

    def test_an_answer_with_a_sources_line_passes_and_the_line_is_cut(self):
        reply = "row|a|b|c\nSources: %s\n" % self.item["id"]
        found, prompts = self.run_grow(reply)
        self.assertEqual(found["research"]["refused"], 0)
        self.assertNotIn(research.LINE_NO_RESEARCH, found["line"])
        self.assertTrue(prompts)
        self.assertEqual(research.strip_sources(reply).strip(), "row|a|b|c")

    def test_a_source_of_another_topic_is_refused(self):
        other = research.append(self.root, "gardening tomatoes", "https://example.org/g", "Tomatoes need sun.", "t", TODAY)
        found, _ = self.run_grow("x\nSources: %s" % other["id"])
        self.assertGreaterEqual(found["research"]["refused"], 1)

    def test_none_possible_passes_only_when_collection_said_so(self):
        tmp2 = planted_tmp()
        self.addCleanup(tmp2.cleanup)
        root2 = make_planted_project(Path(tmp2.name) / "planted")
        (root2 / "main-goal.md").write_text(GOAL, encoding="utf-8")
        research.set_state(root2, "Shop front web goods basket", False, "no helper with web search was ready", TODAY)
        self.root = root2
        found, _ = self.run_grow("x\nSources: none possible, because no helper with web search was ready")
        self.assertEqual(found["research"]["refused"], 0)

    def test_with_research_off_nothing_changes(self):
        found, prompts = self.run_grow("no answer", env={"UMWAYI_RESEARCH": "0"})
        self.assertNotIn("research", found)
        self.assertNotIn("Stored research", prompts[0][1])

    def test_collect_runs_once_for_the_module_and_a_failing_one_never_stops_the_pass(self):
        calls = []

        def collect(topic, today):
            calls.append((topic, today))
            return True
        self.run_grow("x\nSources: " + self.item["id"], collect=collect)
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0][0].startswith("Shop front"))
        found, prompts = self.run_grow("x", collect=lambda t, d: 1 / 0)
        self.assertTrue(prompts)
        self.assertIsNone(found["research"]["collected"])


class Wire(unittest.TestCase):
    def test_the_proven_prompt_no_longer_answers_from_memory(self):
        text = goalproven.proven_prompt("umwayi/", "slice", "abc123")
        self.assertNotIn("own knowledge", text)
        self.assertIn("never from memory", text)
        self.assertIn("Sources: R-0001", text)

    def test_the_collector_uses_the_research_step_with_fakes(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        lines = []
        reply = '{"url": "https://example.org/shop", "excerpt": "A basket keeps goods until the till."}'
        collect = growresearch.collector(tmp.name, run=lambda root, name, prompt: reply, agents=["h1"], out=lines.append,
                                         search=lambda topic: [])
        with mock.patch.dict(os.environ, ON):
            self.assertTrue(collect("Shop front: goods basket", TODAY))
        self.assertEqual(len(research.load(tmp.name)), 1)
        self.assertTrue(any(l.startswith("Research: 1 item stored") for l in lines))


if __name__ == "__main__":
    unittest.main()
