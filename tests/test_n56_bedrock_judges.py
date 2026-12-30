"""n56 (Q-1977, owner YES 2026-12-30).

Item 1: the pool counts a judge vote that waits (a planned goal whose plan has no answer, a task in review with a pull request open) as demand
for the judge role, so the pool line says `floor not met for judge` and not `floor met for all roles` (e2e59: 4 plans waited, 0 judges drawable).
Item 2: the read only Bedrock OpenCode rows sit as judges only when the owner switch `bedrock-judges` is on (off by default), the model is allowed,
its output price is at most US$2.50 per 1M, the credits are above the 5 percent stop and the route is not paused.
Fakes only: scratch roots, planted goal records and agent rows; no helper, no network."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from deploy import judgesupply, shadow
from umwayi import agents, bedrockgate, clienable, goalstate, panel, pool, roleseats

CHEAP = "amazon-bedrock/openai.gpt-oss-120b-1:0"
DEAR = "amazon-bedrock/global.moonshotai.kimi-k3.1"  # output US$20.00 per 1M


def row(name, platform="claude-code", provider=None, model="m", writes=False, read_only=False):
    return NS(name=name, platform=platform, provider=provider, model=model, models=(), aliases=(), kinds=None, writes=writes, timeout_minutes=60,
              read_only=read_only)


ROWS = [row("u-claude", "claude-code"), row("u-opencode", "opencode", "opencode", "opencode/x"),
        row("u-bedrock-read-cheap", "opencode", "amazon-bedrock", CHEAP, read_only=True),
        row("u-bedrock-read-dear", "opencode", "amazon-bedrock", DEAR, read_only=True),
        row("u-bedrock-build", "opencode", "amazon-bedrock", CHEAP, read_only=False),
        row("u-bedrock-read-nova-lite", "opencode", "amazon-bedrock", "amazon-bedrock/amazon.nova-lite-v1:0", read_only=True)]
CREDITS_OK = "version: 1\ncredits:\n  bedrock:\n    total_uu: 12000\n    left_uu: 12000\n    read: 2026-12-23\n"
CREDITS_LOW = "version: 1\ncredits:\n  bedrock:\n    total_uu: 12000\n    left_uu: 500\n    read: 2026-12-23\n"


class PoolDemand(unittest.TestCase):
    """Item 1: the real `pool.slice_pass` on a planted root of goal records."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        roleseats._NEED_MEMO.clear()
        self.addCleanup(roleseats._NEED_MEMO.clear)
        self.goal = {"stopped": False, "refused": False, "approved": False, "guide": "u-guide", "plan": {"answer": None}}
        self.tasks = {}
        for p in (mock.patch.object(goalstate, "list_goals", lambda root: ["G-1"]), mock.patch.object(goalstate, "read_goal", lambda root, g: self.goal),
                  mock.patch.object(goalstate, "list_tasks", lambda root, g: list(self.tasks)),
                  mock.patch.object(goalstate, "read_task", lambda root, g, t: {"state": self.tasks[t]}),
                  mock.patch.object(goalstate, "builder_of", lambda root, g, t: "u-builder")):
            p.start()
            self.addCleanup(p.stop)

    def run_pass(self, queued=(), plans=()):
        lines = []
        pool.slice_pass(self.root, list(queued), list(plans), out=lines.append, environ={"UMWAYI_POOL_SIZE": "6"}, slice_id="s1",
                        eligible=lambda root, role: [], loaded=[], primer=lambda root, names, out: set(names))
        return lines

    def test_a_planned_goal_with_no_answer_is_judge_demand_and_the_floor_is_not_met(self):
        lines = self.run_pass()
        self.assertNotIn(pool.LINE_MET, lines)
        self.assertIn(pool.LINE_SHORT % ("judge", 0, 6, "no usable helper"), lines)
        self.assertFalse([x for x in lines if x.startswith("Pool: floor not met for") and "judge" not in x], lines)

    def test_a_task_in_review_with_a_pull_request_open_is_judge_demand(self):
        self.goal.update(approved=True)
        self.tasks = {"T-1": "in review"}
        with mock.patch.object(roleseats, "_wait_for", lambda root, found: list(found)):
            lines = self.run_pass()
        self.assertIn(pool.LINE_SHORT % ("judge", 0, 6, "no usable helper"), lines)

    def test_nothing_waiting_keeps_the_floor_met_line(self):
        self.goal.update(approved=True)
        self.assertIn(pool.LINE_MET, self.run_pass())

    def test_a_task_in_review_whose_pull_request_is_closed_is_no_demand(self):
        self.goal.update(approved=True)
        self.tasks = {"T-1": "in review"}
        with mock.patch.object(roleseats, "_wait_for", lambda root, found: []):
            self.assertIn(pool.LINE_MET, self.run_pass())

    def test_a_fault_in_the_goal_records_gives_no_demand_and_no_raise(self):
        with mock.patch.object(goalstate, "list_goals", side_effect=OSError("x")):
            self.assertIn(pool.LINE_MET, self.run_pass())


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("UMWAYI_CLI_")}
        self.rows = list(ROWS)
        for p in (mock.patch.object(agents, "load", lambda root: list(self.rows)), mock.patch.dict(os.environ, self.env, clear=True),
                  mock.patch.object(roleseats, "rules_closed", lambda root, names: set()), mock.patch.object(roleseats, "rule_open", lambda root, n: True)):
            p.start()
            self.addCleanup(p.stop)
        self.credits(CREDITS_OK)

    def credits(self, text):
        Path(self.root, "credits.yaml").write_text(text, encoding="utf-8")

    def switch(self, word):
        os.environ[clienable.env_name("bedrock-judges")] = word

    def judges(self):
        return roleseats.eligible(self.root, "judge")

    def out(self):
        return shadow.roster_left_out(self.root, self.judges())


class Switch(Base):
    def test_the_switch_is_off_by_default_and_is_a_known_name(self):
        self.assertIn("bedrock-judges", clienable.CLIS)
        self.assertIn("bedrock-judges", clienable.DEFAULT_OFF)
        self.assertFalse(clienable.is_on("bedrock-judges", {}))
        self.assertEqual(clienable.env_name("bedrock-judges"), "UMWAYI_CLI_BEDROCK_JUDGES")
        self.assertEqual(clienable.flag_name("bedrock-judges"), "SWITCH_CLI_BEDROCK_JUDGES")

    def test_the_owner_command_turns_it_on_and_the_code_never_does(self):
        store = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(store, ignore_errors=True))
        said = []
        self.assertEqual(clienable.command(["enable", "bedrock-judges"], store, "self", {}, said.append), 0)
        self.assertEqual((Path(store) / "SWITCH_CLI_BEDROCK_JUDGES").read_text().strip(), "on")
        self.assertTrue(clienable.is_on("bedrock-judges", {}, store))
        self.assertEqual(clienable.command(["reset", "bedrock-judges"], store, "self", {}, said.append), 0)
        self.assertFalse(clienable.is_on("bedrock-judges", {}, store))
        self.assertIn("CLI bedrock-judges: off (default)", clienable.list_lines({}, None))

    def test_the_switch_does_not_change_the_route_switch_or_the_agent_cli(self):
        self.assertEqual(clienable.cli_of("opencode", "amazon-bedrock"), "bedrock-opencode")
        self.assertTrue(clienable.agent_is_on("opencode", {}, "amazon-bedrock"))


class Eligible(Base):
    def test_off_no_bedrock_row_judges_and_the_word_is_cli_off(self):
        self.assertEqual([n for n in self.judges() if "bedrock" in n], [])
        got = self.out()
        self.assertEqual(got["u-bedrock-read-cheap"], "cli_off")
        self.assertEqual(got["u-bedrock-read-dear"], "cli_off")
        self.assertIn("u-claude", self.judges())
        self.assertIn("u-opencode", self.judges())

    def test_on_the_cheap_reader_judges_and_the_dear_one_is_out_with_price_over(self):
        self.switch("1")
        self.assertIn("u-bedrock-read-cheap", self.judges())
        self.assertNotIn("u-bedrock-read-dear", self.judges())
        self.assertEqual(self.out()["u-bedrock-read-dear"], "price_over")

    def test_a_row_that_is_not_read_only_and_a_model_off_the_list_stay_out(self):
        self.switch("1")
        got = self.out()
        self.assertEqual(got["u-bedrock-build"], "not_read_only")
        self.assertEqual(got["u-bedrock-read-nova-lite"], "model_out")

    def test_the_credit_floor_closes_the_reader(self):
        self.switch("1")
        self.credits(CREDITS_LOW)
        self.assertNotIn("u-bedrock-read-cheap", self.judges())
        self.assertEqual(self.out()["u-bedrock-read-cheap"], "credit_floor")

    def test_no_credit_reading_closes_the_reader(self):
        self.switch("1")
        os.unlink(Path(self.root, "credits.yaml"))
        self.assertNotIn("u-bedrock-read-cheap", self.judges())
        self.assertEqual(self.out()["u-bedrock-read-cheap"], "credit_floor")

    def test_a_paused_route_closes_the_reader(self):
        self.switch("1")
        self.assertTrue(roleseats.route_pause_write(self.root, int(time.time()) + 600, 1))
        self.assertNotIn("u-bedrock-read-cheap", self.judges())
        self.assertIn(self.out()["u-bedrock-read-cheap"], ("benched",))

    def test_the_other_roles_are_not_gated_by_the_switch(self):
        for kind in ("guide", "tester"):
            self.assertIn("u-bedrock-read-cheap", roleseats.eligible(self.root, kind))

    def test_the_price_rule_is_the_one_of_the_builders(self):
        self.assertEqual(roleseats.JUDGE_MAX_OUTPUT_MICROS, bedrockgate.WORST_MICROS_PER_MTOK)
        self.assertEqual(roleseats.JUDGE_MAX_OUTPUT_MICROS, int(agents.BEDROCK_OPENCODE_MAX_OUTPUT_USD * 1_000_000))
        for model in ("openai.gpt-oss-120b-1:0", "qwen.qwen3-coder-next", "minimax.minimax-m2.5", "global.amazon.nova-2-lite-v1:0"):
            self.assertIsNone(roleseats.bedrock_model_word(model), model)
        for model, word in (("global.moonshotai.kimi-k3.1", "price_over"), ("global.amazon.ergo-1.0", "model_out"), ("amazon.nova-pro-v1:0", "model_out"),
                            ("anthropic.claude-x", "model_out"), ("global.zai.glm-5.4", "price_over"), ("openai.gpt-oss-999b", "price_unknown")):
            self.assertEqual(roleseats.bedrock_model_word(model), word, model)
        self.assertEqual(roleseats.bedrock_model_word(CHEAP, {"openai.gpt-oss-120b-1:0": (1, 2_500_001)}), "price_over")


class Supply(Base):
    NAMES = ["u-claude", "u-opencode", "u-bedrock-read-cheap"]

    def lines(self):
        with mock.patch.object(shadow, "platforms_of", lambda root, names: [next(r.platform for r in ROWS if r.name == n) for n in names]):
            return judgesupply.lines(self.root, self.NAMES, "x", set())

    def test_off_there_is_no_bedrock_line(self):
        self.assertFalse([x for x in self.lines() if "Bedrock reader judges" in x])

    def test_on_one_line_with_rows_cheapest_model_credits_and_voices(self):
        self.switch("1")
        got = [x for x in self.lines() if "Bedrock reader judges" in x]
        self.assertEqual(got, ["Judge supply: Bedrock reader judges are on (1 row, cheapest model openai.gpt-oss-120b-1:0, credits left 12000 UU); "
                               "bedrock (1 voice) counts as its own helper"])

    def test_two_models_are_two_voices_of_one_route(self):
        self.switch("1")
        self.rows.append(row("u-bedrock-read-qwen", "opencode", "amazon-bedrock", "amazon-bedrock/qwen.qwen3-coder-next", read_only=True))
        got = roleseats.bedrock_judge_supply(self.root)
        self.assertEqual((got[0], got[1], got[3]), (2, "openai.gpt-oss-120b-1:0", 2))

    def test_no_key_or_token_is_in_the_line(self):
        self.switch("1")
        with mock.patch.dict(os.environ, {"AWS_SECRET_ACCESS_KEY": "SECRETVALUE", "AWS_BEARER_TOKEN_BEDROCK": "TOKENVALUE"}):
            text = "\n".join(self.lines())
        self.assertNotIn("SECRETVALUE", text)
        self.assertNotIn("TOKENVALUE", text)


class HelperIdentity(unittest.TestCase):
    def test_a_bedrock_reader_is_its_own_helper_since_n57(self):
        """n57 (owner order 2026-12-30): the route has the helper key `bedrock-opencode`, so a Bedrock voice and u-opencode are two helpers; a panel
        of Bedrock voices only is still one helper. The inverse of the n56 pin."""
        self.assertIn("bedrock-opencode", panel.PANEL_PLATFORMS)
        self.assertIsNone(panel.platforms_problem(["opencode", "bedrock-opencode"], cap=None))
        self.assertIsNotNone(panel.platforms_problem(["bedrock-opencode", "bedrock-opencode", "bedrock-opencode"], cap=None))
        self.assertIsNotNone(panel.platforms_problem(["opencode", "opencode", "opencode"], cap=None))


if __name__ == "__main__":
    unittest.main()
