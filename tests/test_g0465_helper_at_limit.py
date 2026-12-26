"""G-0465: a queue vote prompt carries the judge block, and a judge run that ends with a usage limit also writes the helper record when no
other agent of that helper is free or every model of the judge is out. Fake clock, planted root, no network."""
import json
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import judgelog, judgeprime, panelstep, shadow
from umwayi import diligence, modelturn, roleseats

T0 = 1_800_000_000


def _row(name, plat, work, extra=()):
    return ["  - name: " + name, "    platform: " + plat, "    command: " + plat, f"    workdir: {work}", *extra]


class Planted(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "r"
        self.root.mkdir()
        work = self.work = Path(tmp.name) / "w"
        work.mkdir()
        lines = ["agents:"] + _row("d-one", "droid", work) + _row("d-two", "droid", work) + _row("g-one", "grok", work)
        (self.root / "agents.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")


class QueueVoteTests(unittest.TestCase):
    def test_the_queue_vote_prompt_carries_the_judge_block_and_stays_short_for_copilot(self):
        seen = []
        roles = types.SimpleNamespace(judges=("a", "b"))

        def run(root, agent, prompt):
            seen.append(prompt)
            return ""
        with mock.patch.object(panelstep, "_platform_of", return_value="copilot"), \
                mock.patch.object(panelstep.shadow, "context_facts", return_value=("x" * 50000, "line")):
            panelstep._vote_text("/nonexistent", "queue decision Q-1", panelstep.QUEUE_QUESTION, roles, run, nonce=lambda: "n1",
                                 data="Queue decision Q-1: t\nRecommendation of the guide: r", changed=None, planned=[], out=lambda line: None)
        self.assertTrue(seen)
        for prompt in seen:
            # G-0699: a queue decision has no report, so its judge gets JUDGE_BLOCK_QUEUE, not the report block
            self.assertIn(diligence.JUDGE_BLOCK_QUEUE.rstrip("\n"), prompt)
            self.assertLess(len(prompt.encode("utf-8")), judgeprime.ARGV_DATA_CAP + 3000)


class HelperRecordTests(Planted):
    def test_the_last_free_agent_of_a_helper_takes_the_helper_with_it(self):
        roleseats.mark_out(self.root, "d-one", until=T0 + 900, now=T0)
        self.assertTrue(modelturn.mark_helper_after_judge_limit(self.root, "d-two", T0 + 900, "x", now=T0 + 1))  # d-one is out already
        self.assertEqual(roleseats.helpers_out(self.root, now=T0 + 2), {"droid"})
        self.assertEqual(roleseats.read_until(self.root, roleseats.HELPER_FILE, "helpers")["droid"], T0 + 900)
        self.assertEqual(roleseats.helpers_out(self.root, now=T0 + 900), set(), "back at the same return time")

    def test_another_free_agent_keeps_the_helper_in(self):
        self.assertFalse(modelturn.mark_helper_after_judge_limit(self.root, "d-one", T0 + 900, "x", now=T0))
        self.assertEqual(roleseats.helpers_out(self.root, now=T0 + 1), set())

    def test_a_sole_agent_of_its_helper_takes_it_out(self):
        self.assertTrue(modelturn.mark_helper_after_judge_limit(self.root, "g-one", T0 + 600, "x", now=T0))
        self.assertEqual(roleseats.helpers_out(self.root, now=T0 + 599), {"grok"})
        self.assertEqual(roleseats.helpers_out(self.root, now=T0 + 600), set())

    def test_every_model_out_takes_the_helper_even_with_a_free_sibling(self):
        (self.root / "agents.yaml").write_text("agents:\n" + "\n".join(
            _row("o-one", "droid", self.work, ["    models: [m-one, m-two]"])
            + _row("o-two", "droid", self.work)) + "\n", encoding="utf-8")
        agent = types.SimpleNamespace(name="o-one", platform="droid", model="", models=("m-one", "m-two"), workdir=str(self.work))
        (self.root / ".umwayi").mkdir(exist_ok=True)
        modelturn.mark_used_up(self.root, agent, "m-one", "x", until=T0 + 700, now=T0)
        self.assertFalse(modelturn.mark_helper_after_judge_limit(self.root, "o-one", T0 + 700, "x", now=T0 + 1), "one model is still free")
        modelturn.mark_used_up(self.root, agent, "m-two", "x", until=T0 + 800, now=T0)
        self.assertTrue(modelturn.mark_helper_after_judge_limit(self.root, "o-one", T0 + 700, "x", now=T0 + 1))
        self.assertEqual(roleseats.helpers_out(self.root, now=T0 + 2), {"droid"})

    def test_a_past_or_missing_return_time_writes_nothing(self):
        for until in (None, T0 - 5, "soon"):
            self.assertFalse(modelturn.mark_helper_after_judge_limit(self.root, "g-one", until, "x", now=T0))
        self.assertEqual(roleseats.helpers_out(self.root, now=T0), set())

    def test_an_unknown_agent_never_raises(self):
        self.assertFalse(modelturn.mark_helper_after_judge_limit(self.root, "nobody", T0 + 60, "x", now=T0))

    def test_the_judge_wrapper_writes_the_helper_record_with_the_same_return_time(self):
        def inner(root, agent, prompt, *a, **k):
            shadow._note("ran", 2, True, klass="usage_limit")
            return "Usage limit reached. It resets in 3 hours."
        log = judgelog.JudgeLog(lambda line: None, inner=inner, clock=lambda: 1.0)
        before = time.time()
        log.run(str(self.root), "g-one", "You are a judge.\nNonce: ab12cd34")
        names = roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names")["g-one"]
        helpers = roleseats.read_until(self.root, roleseats.HELPER_FILE, "helpers")["grok"]
        self.assertEqual(names, helpers)
        self.assertAlmostEqual(helpers, before + 10800, delta=30)
        self.assertIn("grok", roleseats.helpers_out(self.root))


if __name__ == "__main__":
    unittest.main()
