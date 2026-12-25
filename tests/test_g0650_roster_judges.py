"""G-0650: the panel keeps at least two judges per role (and two different helpers) with the shape and names of the live roster.
The fixture is built here (no live file is read): the same 49 agent names, platforms and write flags as the owner's agents.yaml."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from deploy import shadow
from umwayi import panel

CC, OC, CP, DR = "claude-code", "opencode", "copilot", "droid"
READ_ROWS = [("u-muse", "muse"), ("u-muse2", "muse"), ("u-guide2", CC), ("u-guide", CC), ("u-tester", CC), ("u-opencode", OC), ("u-copilot", CP), ("u-codex", "codex"), ("u-droid", DR),
             ("u-vibe", "vibe"), ("u-agy", "antigravity"), ("u-cursor", "cursor"), ("u-grok", "grok"), ("u-hermes", "hermes")]
READ_ROWS += [(f"u-bedrock-read-{m}", OC) for m in ("gptoss120b", "qwen-coder", "qwen-next", "minimax", "gptoss20b", "nova-lite", "nova2-lite", "nova-micro")]
BUILD_ROWS = [("u-muse-build", "muse"), ("u-builder", CC), ("u-opencode-build", OC), ("u-copilot-build", CP), ("u-codex-build", "codex"), ("u-droid-build", DR), ("u-vibe-build", "vibe"),
              ("u-agy-build", "antigravity"), ("u-cursor-build", "cursor"), ("u-grok-build", "grok"), ("u-hermes-build", "hermes")]
BEDROCK = ("gptoss20b", "gptoss120b", "qwen-coder", "qwen-next", "minimax", "nova-lite", "nova-micro", "nova2-lite")
BUILD_ROWS += [(f"u-bedrock-opencode-{m}", OC) for m in BEDROCK] + [(f"u-bedrock-aider-{m}", "bedrock-aider") for m in BEDROCK]
# u-builder and u-opencode-build and the bedrock opencode rows write through their own platform rules in the owner's file; here only `writes: true` rows are listed
WRITES = {n for n, p in BUILD_ROWS if n == "u-muse-build" or n not in ("u-builder", "u-opencode-build") and not n.startswith("u-bedrock-opencode-")}

PANEL = ["u-guide", "u-opencode", "u-copilot", "u-droid", "u-codex", "u-vibe"]  # G-0669: the shipped self panel; u-codex and u-vibe are the stand-ins
GUIDES = ["u-guide2", "u-copilot", "u-opencode", "u-droid", "u-codex", "u-vibe", "u-agy", "u-cursor", "u-grok",
          "u-bedrock-read-gptoss120b", "u-bedrock-read-qwen-coder", "u-bedrock-read-qwen-next", "u-bedrock-read-minimax"]
TESTERS = ["u-tester"] + GUIDES[1:]
BUILDERS = [n for n, _ in BUILD_ROWS]


COMMAND = {"claude-code": "claude", "antigravity": "agy", "cursor": "agent", "bedrock-aider": "aider"}


def agents_yaml(workdir="/tmp"):
    out = ["agents:"]
    for name, plat in READ_ROWS + BUILD_ROWS:
        out += [f"  - name: {name}", f"    platform: {plat}", f"    command: {COMMAND.get(plat, plat)}", f"    workdir: {workdir}", "    timeout_minutes: 10"]
        if plat == OC:
            bed = "bedrock" in name
            out += ["    provider: " + ("amazon-bedrock" if bed else "opencode"), "    model: " + ("amazon-bedrock/openai.gpt-oss-120b-1:0" if bed else "opencode/free-model")]
            if "read" in name:
                out += ["    read_only: true"]
        if plat == "bedrock-aider":
            out += ["    models:", "      - openai.gpt-oss-120b-1:0"]
        if plat == "muse":
            out += ["    model: muse-spark-1.3", "    effort: medium", "    max_turns: 12"]
        if plat == CC:
            out += ["    model: claude-sonnet-5-5", "    effort: medium", "    max_turns: 40"]
        if name in WRITES:
            out += ["    writes: true"]
    return "\n".join(out) + "\n"


class RosterJudgeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.work = Path(tempfile.mkdtemp())  # a folder outside the root: the loader refuses a workdir inside it
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)
        (self.root / "agents.yaml").write_text(agents_yaml(str(self.work)))

    def candidates(self, names):
        pl = shadow.platforms_of(self.root, names)
        writers = shadow.writers_of(self.root, names)
        off = shadow.switched_off(self.root, names)
        ro = panel.routeplatform.NO_READ_ONLY
        return [(n, p) for n, p in zip(names, pl) if n not in writers and n not in off and p not in ro and p in panel.PANEL_PLATFORMS]

    def test_the_fixture_has_the_live_roster_size(self):
        self.assertEqual(len(READ_ROWS + BUILD_ROWS), 49)
        self.assertEqual(len({n for n, _ in READ_ROWS + BUILD_ROWS}), 49)

    def test_every_role_has_two_candidates_of_two_helpers(self):
        for role, names in (("panel", PANEL), ("guides", GUIDES), ("testers", TESTERS), ("builders", BUILDERS)):
            got = self.candidates(names)
            self.assertGreaterEqual(len(got), 2, role)
            self.assertGreaterEqual(len({p for _, p in got}), 2, role)

    def test_the_panel_is_a_real_panel(self):
        self.assertIsNone(shadow.panel_problem(self.root, PANEL))

    def test_a_draw_gives_two_judges_and_a_reserve_of_other_helpers(self):
        for i, seed in enumerate(("a" * 16, "b" * 16, "c" * 16, "d" * 16)):
            roles = shadow.judges_for("u-builder", PANEL, seed, f"pr {i}", root=str(self.root))
            self.assertEqual(len(set(roles.judges)), 2)
            self.assertNotIn("u-builder", roles.judges)
            plat = dict(zip(PANEL, shadow.platforms_of(self.root, PANEL)))
            self.assertEqual(len({plat[j] for j in roles.judges}), 2)
            self.assertIsNotNone(roles.reserve)
            self.assertNotIn(roles.reserve, roles.judges)
            self.assertFalse(roles.same_helper)

    def test_with_one_judge_out_two_still_sit(self):
        names = [n for n in PANEL if n != "u-droid"]
        roles = shadow.judges_for("u-builder", names, "e" * 16, "pr 9", root=str(self.root))
        self.assertEqual(len(set(roles.judges)), 2)


if __name__ == "__main__":
    unittest.main()
