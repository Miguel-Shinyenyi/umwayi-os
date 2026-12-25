"""G-0632 (owner, 2026-12-25, chat): every agent is a Bedrock harness agent. The roster below is the one of the owner's agents.yaml
(OpenCode on Bedrock for builders and readers, Aider on Bedrock for builders). A fixture, never the owner's file. Fakes only."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import bedrock_bench, boot, container, shadow
from umwayi import agents, panel, routeplatform

REPO = Path(__file__).resolve().parent.parent
WORK = "/tmp/umwayi-self-agentwork"
MODELS = {"gptoss20b": "openai.gpt-oss-20b-1:0", "gptoss120b": "openai.gpt-oss-120b-1:0", "qwen-coder": "qwen.qwen3-coder-next",
          "qwen-next": "qwen.qwen3-next-80b-a3b", "minimax": "minimax.minimax-m2.5", "nova-lite": "amazon.nova-lite-v1:0",
          "nova-micro": "amazon.nova-micro-v1:0", "nova2-lite": "global.amazon.nova-2-lite-v1:0"}
READERS = ("gptoss20b", "gptoss120b", "qwen-coder", "qwen-next", "minimax", "nova-lite", "nova2-lite")
FAMILY = {"gptoss": "bedrock-gptoss", "qwen": "bedrock-qwen", "minimax": "bedrock-minimax", "nova": "bedrock-nova"}


def roster_text(work=None) -> str:
    work = work or WORK
    rows = ["agents:"]
    for key, mid in MODELS.items():
        rows += [f"  - name: u-bedrock-opencode-{key}", "    platform: opencode", "    command: opencode", f"    workdir: {work}",
                 "    provider: amazon-bedrock", f"    model: amazon-bedrock/{mid}", "    timeout_minutes: 140"]
    for key, mid in MODELS.items():
        rows += [f"  - name: u-bedrock-aider-{key}", "    platform: bedrock-aider", "    command: aider", f"    workdir: {work}",
                 "    writes: true", "    models:", f"      - {mid}", "    timeout_minutes: 90"]
    for key in READERS:
        rows += [f"  - name: u-bedrock-read-{key}", "    platform: opencode", "    command: opencode", f"    workdir: {work}",
                 "    provider: amazon-bedrock", f"    model: amazon-bedrock/{MODELS[key]}", "    read_only: true", "    timeout_minutes: 10"]
    return "\n".join(rows) + "\n"


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.root.mkdir()
        (Path(self.tmp.name) / "work").mkdir()
        (self.root / "agents.yaml").write_text(roster_text(str(Path(self.tmp.name) / "work")), encoding="utf-8")
        self.rows = agents.load(self.root)


class Roster(Case):
    def test_the_roster_is_23_bedrock_harness_agents(self):
        self.assertEqual(len(self.rows), 23)
        for a in self.rows:
            self.assertTrue(agents.is_bedrock_route(a), a.name)
            self.assertIn(a.platform, ("opencode", "bedrock-aider"), a.name)

    def test_every_role_has_at_least_two_agents(self):
        builders = [a for a in self.rows if not a.read_only]
        readers = [a for a in self.rows if a.read_only]
        self.assertEqual((len(builders), len(readers)), (16, 7))
        self.assertEqual(len({routeplatform.helper_of(a) for a in readers}), 4)  # four families can judge

    def test_models_follow_the_owner_rules(self):
        for a in self.rows:
            mid = (a.model or a.models[0]).split("/", 1)[-1]
            self.assertIsNone(agents.bedrock_opencode_refused(mid), a.name)  # not Anthropic, not Legacy, not too dear, on the list
            if mid in bedrock_bench.PRICES:  # amazon.nova-lite-v1:0 has no list row yet: it is booked at the 2.50 worst case (the builder price rule)
                self.assertLessEqual(bedrock_bench.PRICES[mid][1], 2.50, a.name)  # builder output price rule (readers keep to it too)
            self.assertNotIn(mid, agents.BEDROCK_OPENCODE_PRICE_REFUSED, a.name)

    def test_readers_are_read_only_opencode_and_aider_never_reads(self):
        for a in self.rows:
            if a.platform == "bedrock-aider":
                self.assertIn(a.platform, routeplatform.NO_READ_ONLY)
                self.assertTrue(a.writes)
            if a.read_only:
                self.assertEqual(a.platform, "opencode")

    def test_the_project_lists_name_only_roster_agents(self):
        names = {a.name for a in self.rows}
        p = next(x for x in json.loads((REPO / "deploy" / "projects.json").read_text(encoding="utf-8"))["projects"] if x["id"] == "self")
        for key in ("panel", "guides", "builders", "testers"):
            self.assertTrue(set(p[key]) <= names, (key, set(p[key]) - names))
            self.assertGreaterEqual(len(p[key]), 2, key)
        self.assertLessEqual(len(p["panel"]), panel.MAX_PANEL)
        self.assertTrue(set(p["panel"]) <= {a.name for a in self.rows if a.read_only})


class Helpers(Case):
    def test_helper_is_the_model_family(self):
        by = {a.name: routeplatform.helper_of(a) for a in self.rows}
        self.assertEqual(by["u-bedrock-read-gptoss120b"], "bedrock-gptoss")
        self.assertEqual(by["u-bedrock-read-qwen-next"], "bedrock-qwen")
        self.assertEqual(by["u-bedrock-aider-minimax"], "bedrock-minimax")
        self.assertEqual(by["u-bedrock-opencode-nova2-lite"], "bedrock-nova")
        self.assertEqual(set(by.values()), set(FAMILY.values()))

    def test_other_platforms_keep_their_word_and_a_family_is_opencode(self):
        self.assertEqual(routeplatform.helper_of(mock.Mock(platform="claude-code", provider=None)), "claude-code")
        self.assertEqual(routeplatform.helper_of(mock.Mock(platform="opencode", provider="opencode", model="opencode/x")), "opencode")
        self.assertEqual(routeplatform.real_platform("bedrock-qwen"), "opencode")
        self.assertEqual(routeplatform.real_platform("copilot"), "copilot")
        self.assertIn("bedrock-qwen", panel.PANEL_PLATFORMS)


class PanelRule(Case):
    NAMES = ("u-bedrock-read-gptoss120b", "u-bedrock-read-qwen-coder", "u-bedrock-read-minimax", "u-bedrock-read-nova2-lite")

    def test_four_families_are_a_panel(self):
        self.assertIsNone(shadow.panel_problem(self.root, self.NAMES))
        self.assertEqual(shadow.platforms_of(self.root, self.NAMES), ["bedrock-gptoss", "bedrock-qwen", "bedrock-minimax", "bedrock-nova"])

    def test_one_family_is_no_panel(self):
        same = ("u-bedrock-read-qwen-coder", "u-bedrock-read-qwen-next")
        self.assertEqual(shadow.panel_problem(self.root, same), "not_three_platforms")

    def test_the_text_states_the_rule(self):
        for word in ("Bedrock", "model family", "gpt-oss", "Qwen", "MiniMax", "Nova"):
            self.assertIn(word, shadow.PANEL_TEXT)
        self.assertNotIn("Claude Code", shadow.PANEL_TEXT)

    def test_judges_and_reserve_are_three_different_families_never_the_authors(self):
        with mock.patch.object(shadow, "next_vote", lambda root, seed: 3), mock.patch("umwayi.rolerotation.save"), mock.patch("umwayi.rolerotation.mark_used"):
            for author in ("u-bedrock-opencode-qwen-next", "u-bedrock-aider-gptoss20b", "u-bedrock-opencode-nova-lite"):
                roles = shadow.judges_for(author, self.NAMES, "a" * 32, "G-0001/T-01", root=self.root)
                fam = {a.name: routeplatform.helper_of(a) for a in self.rows}
                seats = [roles.judges[0], roles.judges[1], roles.reserve]
                self.assertNotIn(None, seats)
                self.assertEqual(len({fam[n] for n in seats}), 3, seats)
                self.assertNotIn(fam[author], {fam[n] for n in seats})

    def test_the_judge_pool_holds_the_families(self):
        self.assertTrue(set(FAMILY.values()) <= set(shadow.judge_pool({})))


class SignIn(unittest.TestCase):
    PROJECT = mock.Mock(id="self", home="/nonexistent")

    def test_the_fallback_names_families_not_three_clis(self):
        self.assertTrue(all(w in routeplatform.FAMILY_HELPERS for w in container.PANEL_HELPERS))
        line = container.panel_short_line("p", 1)
        self.assertNotIn("claude", line)
        self.assertIn("one helper each of bedrock-gptoss, bedrock-qwen and bedrock-nova", line)

    def test_a_family_needs_no_cli_sign_in_only_the_program(self):
        with_opencode = lambda name: "/usr/bin/opencode" if name == "opencode" else None  # noqa: E731
        run = mock.Mock(side_effect=AssertionError("no command may run"))
        with mock.patch.object(container, "_signed_in", return_value=None):
            report = container.signin_report(self.PROJECT, {}, with_opencode, run, panel_helpers=("bedrock-gptoss", "bedrock-qwen"))
        self.assertEqual((report["signed"], report["unchecked"]), (2, 0))
        self.assertTrue(any("no CLI sign in needed" in line for line in report["lines"]))
        none = lambda name: None  # noqa: E731
        self.assertEqual(container.signin_report(self.PROJECT, {}, none, run, panel_helpers=("bedrock-qwen",))["signed"], 0)

    def test_panel_helpers_of_maps_rows_to_families(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "root").mkdir()
            (Path(t) / "work").mkdir()
            (Path(t) / "root" / "agents.yaml").write_text(roster_text(str(Path(t) / "work")), encoding="utf-8")
            loaded = agents.load(Path(t) / "root")
            project = mock.Mock(panel=("u-bedrock-read-gptoss120b", "u-bedrock-read-qwen-coder", "u-bedrock-read-qwen-next"))
            self.assertEqual(container.panel_helpers_of(project, load=lambda: loaded), ("bedrock-gptoss", "bedrock-qwen"))


class Guide(Case):
    def test_pick_guide_falls_back_to_a_reader_row(self):
        self.assertEqual(boot.pick_guide(self.root, []), "u-bedrock-read-gptoss20b")
        self.assertEqual(boot.pick_guide(self.root, ["u-bedrock-read-minimax"]), "u-bedrock-read-minimax")


if __name__ == "__main__":
    unittest.main()
