"""G-0561: the known gaps of the Bedrock rows and the loop logs, with real code in a temp root. No network, no AWS call, no real harness."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from umwayi import agents, bedrockgate, budget, credits, logbook, units
from tests.test_g0557_harness_gaps import Base, TODAY


class ProviderOnTheRowTests(Base):
    def spend_row(self, agent, platform, uu, provider=None, model=None):
        self.n += 1
        logbook.append(self.root, budget.entry(TODAY, budget.reserve_text(f"{self.n:016x}", agent, platform, uu * units.MICROS_PER_UU, provider, model), "x", "x"))

    def test_a_spend_is_counted_by_provider_after_the_agent_row_is_renamed(self):
        self.credits()
        self.spend_row("u-bedrock-opencode-qwen", "opencode", 2000, "amazon-bedrock", "amazon-bedrock/qwen.qwen3-coder-next")
        self.assertEqual(self.status(), (10000, 12000))
        text = (self.root / "agents.yaml").read_text(encoding="utf-8").replace("u-bedrock-opencode-qwen", "renamed-agent")
        (self.root / "agents.yaml").write_text(text, encoding="utf-8")
        self.assertNotIn("u-bedrock-opencode-qwen", budget.harness_names(self.root))
        self.assertEqual(self.status(), (10000, 12000))  # still counted: the row names the provider
        (self.root / "agents.yaml").unlink()
        self.assertEqual(self.status(), (10000, 12000))  # even with no agents file

    def test_an_older_row_without_a_provider_still_counts_by_agent_name_and_a_free_provider_does_not(self):
        self.credits()
        self.spend("u-bedrock-opencode-qwen", "opencode", 2000)
        self.assertEqual(self.status(), (10000, 12000))
        self.spend_row("u-free-opencode", "opencode", 3000, "opencode", "opencode/big-pickle")
        self.assertEqual(self.status(), (10000, 12000))
        led = budget.read_ledger(self.root)
        rows = list(led.reserves.values())
        self.assertEqual((rows[0].provider, rows[1].provider, rows[1].model), ("", "opencode", "opencode/big-pickle"))

    def test_the_reservation_of_a_run_writes_the_provider_and_model(self):
        self.assertEqual(budget.reserve_text("a" * 16, "x", "opencode", 100, "amazon-bedrock", "amazon-bedrock/qwen.qwen3-coder-next"),
                         "Reserved run " + "a" * 16 + " for agent x (opencode): 100 micros (1 UU) on provider amazon-bedrock model amazon-bedrock/qwen.qwen3-coder-next")
        self.assertNotIn("provider", budget.reserve_text("a" * 16, "x", "opencode", 100, "Bad Word", "bad model"))


# ---- Q-1258: the loop that ended early says why, and a slice with nothing to start says so
import dataclasses  # noqa: E402
import re  # noqa: E402
from unittest import mock  # noqa: E402

from deploy import driver  # noqa: E402
from tests.test_deploy_driver import Case, PROJECT, needs_usr1  # noqa: E402

ASKED = re.compile(r"^Loop end asked \(SIGUSR1\): reason (\w+); used (\d+) s, left (\d+) s$")


@needs_usr1
class LoopEndLinesTests(Case):
    """The real Driver.run with the fake clock and fake loop of the G-0496 tests."""

    def build(self, interrupt, panel_s, work=True):
        d = self.driver(dataclasses.replace(PROJECT, panel=("a", "b", "c")), slice_s=1800)
        self.modes(*["drain"] * 6)
        d._work_kind, d._work_pr, d._work_done = None, None, False

        def judge():
            self.clock += panel_s

        for p in (mock.patch.object(d, "loop_interrupted", lambda ran_s: interrupt(ran_s)), mock.patch.object(d, "loop_has_work", lambda: work),
                  mock.patch.object(d, "judge_new", judge), mock.patch.object(d, "merge_judged", lambda: 0),
                  mock.patch.object(d, "vote_waiting", lambda **kw: 0)):
            p.start()
            self.addCleanup(p.stop)
        return d

    def asked(self):
        return [m.groups() for m in (ASKED.match(line) for line in self.out) if m]

    def test_the_panel_ending_the_loop_names_its_reason_and_the_seconds(self):
        d = self.build(lambda ran_s: ran_s >= 600, 160, work=False)
        d.run()
        got = self.asked()
        self.assertEqual(len(got), 1, self.out)
        self.assertEqual(got[0][0], "panel_work")
        self.assertGreaterEqual(int(got[0][1]), 600)
        self.assertGreater(int(got[0][2]), 0)

    def test_the_slice_end_names_its_reason(self):
        d = self.build(lambda ran_s: False, 1, work=False)
        d.run()
        self.assertIn("slice_end", [g[0] for g in self.asked()], self.out)


@needs_usr1
class SliceEndsEarlyTests(Case):
    def build(self, work):
        d = self.driver(dataclasses.replace(PROJECT, panel=("a", "b", "c")), slice_s=1800)
        self.modes("exit 0")
        d._work_kind, d._work_pr, d._work_done = None, None, False
        for p in (mock.patch.object(d, "queued_tasks", lambda: frozenset()), mock.patch.object(d, "loop_has_work", lambda: work),
                  mock.patch.object(d, "loop_interrupted", lambda ran_s: False), mock.patch.object(d, "judge_new", lambda: 0),
                  mock.patch.object(d, "merge_judged", lambda: 0), mock.patch.object(d, "vote_waiting", lambda **kw: 0)):
            p.start()
            self.addCleanup(p.stop)
        return d

    def early(self):
        return [line for line in self.out if line.startswith("Slice ends early")]

    def test_a_loop_that_ended_with_time_left_and_nothing_startable_says_so(self):
        r = self.build(False).run()
        self.assertEqual((len(self.spawned), r.reason), (1, "loop_ended"), self.out)
        self.assertEqual(self.early(), ["Slice ends early: nothing can start (reason no_task_startable)"])

    def test_open_rows_that_did_not_become_startable_are_owner_waits(self):
        self.build(True).run()
        self.assertEqual(self.early(), ["Slice ends early: nothing can start (reason owner_waits_only)"])

    def test_a_loop_the_panel_ended_says_nothing_of_the_kind(self):
        d = self.build(False)
        with mock.patch.object(d, "loop_interrupted", lambda ran_s: ran_s >= 5):
            self.modes("drain")
            d.run()
        self.assertEqual(self.early(), [])


@needs_usr1
class PlanLaneAskTests(Case):
    def test_the_plan_lane_ask_names_loop_ended(self):
        import time
        self.modes("exit 0", "drain")
        d = self.driver(dataclasses.replace(PROJECT, loops=1, lanes=True), slice_s=400)

        def in_order(argv, environ):  # one stand-in at a time takes its line of the script
            before = self.script.read_text(encoding="utf-8")
            p = self.spawn(argv, environ)
            for _ in range(500):
                if self.script.read_text(encoding="utf-8") != before or p.poll() is not None:
                    break
                time.sleep(0.01)
            return p
        d.spawn = in_order
        d.run()
        got = [m.groups() for m in (ASKED.match(line) for line in self.out) if m]
        self.assertEqual([g[0] for g in got], ["loop_ended"], self.out)


# ---- Aider limits per model (model cards read 2026-12-24)
from umwayi import aiderbedrock as ab  # noqa: E402


class AiderLimitsTests(unittest.TestCase):
    def test_every_model_has_a_confirmed_row_with_a_card_page_and_the_numbers_are_whole(self):
        self.assertEqual(set(ab.LIMITS), set(ab.MODELS))
        for model, (context, out, url, status) in ab.LIMITS.items():
            self.assertTrue(url.startswith("https://docs.aws.amazon.com/bedrock/") and url.endswith(".html"), model)
            self.assertEqual(status, "confirmed", model)
            self.assertTrue(isinstance(context, int) and isinstance(out, int) and 0 < out < context, model)

    def test_metadata_uses_the_numbers_of_each_model(self):
        got = {m: next(iter(ab.metadata(m).values())) for m in ab.MODELS}
        self.assertEqual(got["global.amazon.nova-2-lite-v1:0"]["max_input_tokens"], 1000000)
        self.assertEqual(got["global.amazon.nova-2-lite-v1:0"]["max_output_tokens"], 64000)
        self.assertEqual(got["qwen.qwen3-next-80b-a3b"]["max_output_tokens"], 8000)
        self.assertEqual(got["amazon.nova-micro-v1:0"]["max_input_tokens"], 128000)
        for m, row in got.items():
            self.assertEqual((row["max_input_tokens"], row["max_output_tokens"]), ab.LIMITS[m][:2], m)

    def test_the_reply_cap_is_never_above_the_card_or_8192(self):
        for m in ab.MODELS:
            cap = ab.reply_tokens(m)
            self.assertLessEqual(cap, min(8192, ab.LIMITS[m][1]), m)
            self.assertIn(f"max_tokens: {cap}\n", ab.settings_text(m))
        self.assertEqual(ab.reply_tokens("qwen.qwen3-next-80b-a3b"), 8000)
        self.assertEqual(ab.reply_tokens("openai.gpt-oss-120b-1:0"), 8192)

    def test_a_model_with_no_card_number_keeps_the_conservative_defaults(self):
        self.assertEqual(ab.limits("not.a.model"), (ab.CONTEXT_TOKENS, ab.MAX_REPLY_TOKENS))
        old = ab.LIMITS["qwen.qwen3-coder-next"]
        try:
            ab.LIMITS["qwen.qwen3-coder-next"] = (None, None, old[2], "unconfirmed")
            self.assertEqual(ab.limits("qwen.qwen3-coder-next"), (128000, 8192))
        finally:
            ab.LIMITS["qwen.qwen3-coder-next"] = old


if __name__ == "__main__":
    unittest.main()
