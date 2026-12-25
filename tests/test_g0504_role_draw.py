"""G-0504 (owner order, 2026-12-23): every helper takes part in the builder and tester seats. The agents are the real names of the
project's lists (deploy/projects.json) on the platforms of the owner's agents.yaml; the judges are not asked."""
import json
import unittest
from pathlib import Path

from deploy import panelstep
from unittest import mock

from tests.test_panel_approves import Case
from umwayi import goalstate as gs
from umwayi import needsyou, rolerotation, roleseats

REPO = Path(__file__).resolve().parent.parent
PLAT = {"u-copilot": "copilot", "u-codex": "codex", "u-droid": "droid", "u-vibe": "vibe", "u-agy": "antigravity",
        "u-cursor": "cursor", "u-grok": "grok", "u-hermes": "hermes", "u-opencode": "opencode", "u-muse": "muse",
        "u-builder": "claude-code", "u-tester": "claude-code", "u-guide": "claude-code", "u-guide2": "claude-code"}
CMD = {"claude-code": "claude", "antigravity": "agy", "cursor": "agent"}


def project():
    return next(p for p in json.loads((REPO / "deploy" / "projects.json").read_text(encoding="utf-8"))["projects"] if p["id"] == "self")


BEDROCK_MODELS = {"gptoss20b": "openai.gpt-oss-20b-1:0", "gptoss120b": "openai.gpt-oss-120b-1:0", "qwen-coder": "qwen.qwen3-coder-next",
                  "qwen-next": "qwen.qwen3-next-80b-a3b", "minimax": "minimax.minimax-m2.5", "nova-lite": "amazon.nova-lite-v1:0",
                  "nova-micro": "amazon.nova-micro-v1:0", "nova2-lite": "global.amazon.nova-2-lite-v1:0"}


def bedrock_rows(name, work):
    harness, key = name[len("u-bedrock-"):].split("-", 1)
    mid = BEDROCK_MODELS[key]
    if harness == "opencode":
        return [f"  - name: {name}", "    platform: opencode", "    command: opencode", f"    workdir: {work}", "    provider: amazon-bedrock",
                f"    model: amazon-bedrock/{mid}", "    timeout_minutes: 140"]
    return [f"  - name: {name}", "    platform: bedrock-aider", "    command: aider", f"    workdir: {work}", "    writes: true", "    models:",
            f"      - {mid}", "    timeout_minutes: 60"]


def rows(work):
    out, seen = [], set()
    p = project()
    for name in p["builders"] + p["testers"] + p["guides"]:
        if name in seen:
            continue
        seen.add(name)
        if name.startswith(("u-bedrock-opencode-", "u-bedrock-aider-")):  # G-0559: the 16 Bedrock harness builders, rows as the owner's agents.yaml holds them
            out += bedrock_rows(name, work)
            continue
        build = name.endswith("-build")
        plat = PLAT.get(name[:-6] if build else name, "claude-code")
        extra = ["    provider: opencode", "    model: opencode/x"] if plat == "opencode" else (["    model: muse-spark-1.3", "    effort: medium"] if plat == "muse" else [])
        out += [f"  - name: {name}", f"    platform: {plat}", f"    command: {CMD.get(plat, plat)}", f"    workdir: {work}",
                f"    timeout_minutes: {140 if build else 10}"] + extra + (["    writes: true"] if build and plat not in ("claude-code", "opencode") else [])
    return "\n".join(out) + "\n"


class RealNames(Case):
    def setUp(self):
        super().setUp()
        path = self.root / "agents.yaml"
        path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n" + rows(self.work), encoding="utf-8")
        self.allow("panel_approve")
        self.said = []

    def draws(self, n, builders=None, testers=None):
        out = []
        for _ in range(n):
            goal = self.g_start()
            ok = panelstep._approve_as_before(str(self.root), goal, self.said.append,
                                              builders=tuple(project()["builders"] if builders is None else builders),
                                              testers=tuple(project()["testers"] if testers is None else testers))
            g = gs.read_goal(self.root, goal)
            out.append((ok, g.get("builder"), g.get("tester")))
        return out

    def test_nine_approvals_in_a_row_give_nine_different_helpers_in_both_seats(self):
        self.g_approved()
        got = self.draws(9)
        self.assertTrue(all(ok for ok, _b, _t in got), got)
        plat = needsyou._platforms(self.root).get
        self.assertEqual(len({plat(b) for _ok, b, _t in got}), 9, got)
        self.assertEqual(len({plat(t) for _ok, _b, t in got}), 9, got)
        for _ok, b, t in got:
            self.assertNotEqual(plat(b), plat(t))

    def test_a_tester_the_approval_refuses_passes_to_the_next_in_turn_not_to_the_last_goals_tester(self):
        self.g_approved()
        real = self.gate

        def gate(root, name, workdir=None):
            return type("R", (), {"code": 1, "problems": []})() if name in ("u-copilot", "u-droid") else real(root, name, workdir)
        self.gate = gate
        got = self.draws(4, builders=("u-codex-build", "u-vibe-build", "u-agy-build", "u-cursor-build"))
        self.assertTrue(all(ok for ok, _b, _t in got), got)
        self.assertNotIn("u-tester", [t for _ok, _b, t in got][1:], got)
        self.assertEqual(len({t for _ok, _b, t in got}), 4, got)

    def test_with_no_list_and_the_container_word_the_draw_is_from_every_free_helper(self):
        self.g_approved()
        got = self.draws(3, builders=(), testers=())
        self.assertEqual({b for _ok, b, _t in got}, {"claude-build"}, "no word: the last builder stays, as before")
        with mock.patch.dict("os.environ", {roleseats.ALL_ENV: "1"}):
            got = self.draws(6, builders=(), testers=())
        self.assertGreaterEqual(len({b for _ok, b, _t in got}), 5, got)
        self.assertGreaterEqual(len({t for _ok, _b, t in got}), 5, got)

    def test_the_draw_line_and_the_use_line(self):
        self.g_approved()
        goal = self.g_start()
        self.said.clear()
        panelstep._approve_as_before(str(self.root), goal, self.said.append, builders=tuple(project()["builders"]),
                                     testers=tuple(project()["testers"]))
        g = gs.read_goal(self.root, goal)
        line = next(x for x in self.said if x.startswith("Role draw:"))
        self.assertRegex(line, r"^Role draw: goal G-\d+ builder " + g["builder"] + r" \(least recently used of \d+ free\), tester " + g["tester"] + "$")
        use = rolerotation.use_line(self.root)
        self.assertTrue(use.startswith("Role seats drawn today: builder "), use)  # G-0671m (B42): on purpose, a seat counts when drawn, not when its run starts
        self.assertIn("tester ", use)
        self.assertEqual(rolerotation.used_today(self.root, "builder", "1999-01-01"), {})

    def test_the_sixteen_bedrock_harness_builders_can_be_drawn_and_each_switch_governs_its_own_rows(self):  # G-0559
        from umwayi import clienable
        self.g_approved()
        names = [n for n in project()["builders"] if n.startswith(("u-bedrock-opencode-", "u-bedrock-aider-"))]
        self.assertEqual(len(names), 16)
        got = self.draws(16, builders=names)
        self.assertTrue(all(ok for ok, _b, _t in got), got)
        platforms = {b.split("-")[2] for _ok, b, _t in got}
        self.assertTrue({b for _ok, b, _t in got} <= set(names) and platforms == {"opencode", "aider"}, got)  # the draw is by helper word: one name stands for its platform
        self.assertTrue(clienable.agent_is_on("opencode", {}, "amazon-bedrock") and clienable.agent_is_on("bedrock-aider", {}))
        bed = lambda env: {n for n in roleseats.eligible(self.root, "builder", env) if n.startswith(("u-bedrock-opencode-", "u-bedrock-aider-"))}  # the pool asks each row's own switch
        self.assertEqual(bed({}), set(names))
        self.assertEqual(bed({"UMWAYI_CLI_BEDROCK_OPENCODE": "0"}), {n for n in names if "-aider-" in n})
        self.assertEqual(bed({"UMWAYI_CLI_BEDROCK_AIDER": "0"}), {n for n in names if "-opencode-" in n})
        self.assertIn("u-opencode-build", roleseats.eligible(self.root, "builder", {"UMWAYI_CLI_BEDROCK_OPENCODE": "0"}))  # the other OpenCode rows are not touched

    def test_the_owners_own_names_stay(self):
        goal = self.g_start()
        self.assertEqual(self.g_approve(goal, builder="u-codex-build", tester="u-vibe", model=None, effort=None), 0, self.err)
        g = gs.read_goal(self.root, goal)
        self.assertEqual((g["builder"], g["tester"]), ("u-codex-build", "u-vibe"))


if __name__ == "__main__":
    unittest.main()
