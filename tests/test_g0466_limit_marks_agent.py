"""G-0466 (a): a builder, tester or guide run that ends with a usage limit marks that agent out until its return time, and the next
role draw skips it. Goes through the real `agents.run_agent` (the real `_Run`), with a fake child CLI that prints the limit text.

Also (d): Claude Code is held to one session per agent per folder, the same rule as Muse (G-0454)."""
import contextlib
import os
import stat
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.agents.support import BUDGET_YES, ROOMY_UNITS
from umwayi import agents, helpersession, kill, roleseats

DROID_402 = ('402 {"detail":"You\'re out of free usage.\\nConnect ChatGPT or add your own API key to keep going.","status":402,'
             '"title":"Payment Required","code":"free_droid_core_unavailable"}')
COPILOT_LIMIT = "Error: You have hit your premium request limit. Wait for the monthly reset or upgrade your plan."
RULES = """rules:
  - id: agent-yes
    title: the agents may start
    text: The test agents may start.
    verdict: yes
    matchers:
      type: agent_run
      agent: {names}
"""
DAY = "2026-12-22"
UUID = "11111111-2222-3333-4444-555555555555"


class RealPathTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root, self.work, self.bin = self.base / "root", self.base / "work", self.base / "bin"
        for d in (self.root, self.work, self.bin):
            d.mkdir()
        (self.root / kill.STATE_DIR).mkdir()
        rules = RULES.format(names="[w-droid, w-copilot]")
        (self.root / "rules.yaml").write_text(rules.rstrip("\n") + "\n" + BUDGET_YES, encoding="utf-8")
        (self.root / "units.yaml").write_text(ROOMY_UNITS, encoding="utf-8")

    def child(self, command, text, stream, code):
        path = self.bin / command
        path.write_text("#!/bin/sh\ncase \"$1\" in --version|-v|version) echo 1.0.0; exit 0;; esac\nprintf '%s\\n' \"$LIMIT_TEXT\" >&" + stream + "\nexit " + str(code) + "\n")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)

    def run_one(self, platform, command, text, stream="2", code=1):
        self.child(command, text, stream, code)
        agent = agents.Agent(name="w-" + platform, platform=platform, command=command, transport="cli", workdir=str(self.work), max_turns=7)
        env = {"PATH": str(self.bin) + os.pathsep + os.environ.get("PATH", ""), "LIMIT_TEXT": text}
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.dict(os.environ, env))
            stack.enter_context(mock.patch.object(agents, "load", lambda r, g=None: [agent]))
            stack.enter_context(mock.patch.object(helpersession, "use", lambda *a, **k: contextlib.nullcontext(None)))
            result = agents.run_agent(self.root, agent.name, "do the task", lambda: DAY)
        return agent, result

    def test_a_droid_402_limit_marks_the_agent_out_and_the_draw_skips_it(self):
        agent, result = self.run_one("droid", "droid", DROID_402)
        self.assertNotEqual(result.code, 0)
        self.assertIn(agent.name, roleseats.out_today_names(self.root))
        self.assertNotIn(agent.name, roleseats.out_today_names(self.root, now=time.time() + 40 * 86400))  # back at its return time

    def test_a_copilot_style_limit_marks_the_agent_out(self):
        agent, result = self.run_one("copilot", "copilot", COPILOT_LIMIT)
        self.assertNotEqual(result.code, 0)
        self.assertIn(agent.name, roleseats.out_today_names(self.root))

    def test_a_plain_failure_marks_nothing(self):
        agent, result = self.run_one("droid", "droid", "boom: network down")
        self.assertNotIn(agent.name, roleseats.out_today_names(self.root))


class ClaudeFolderTests(unittest.TestCase):
    """Claude Code resumes a session only in the folder it was made in, so a task builder in a goal worktree gets a session of its own."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.home = Path(tmp.name) / "root", Path(tmp.name) / "home"
        self.root.mkdir()
        store = self.home / ".claude" / "projects" / "p1"
        store.mkdir(parents=True)
        (store / (UUID + ".jsonl")).write_text("{}\n")

    def use(self):
        return helpersession.use(self.root, "cc", "claude-code", wait_s=0, environ={}, home=self.home)

    def test_the_record_keeps_a_folder_hash_and_no_path(self):
        with self.use() as first:
            first.note_start(cli_id=UUID, folder="/w/agentwork")
        rec = helpersession.read_record(self.root, "cc")
        self.assertEqual(rec["folder"], helpersession.folder_word("/w/agentwork"))
        self.assertNotIn("/w/agentwork", str(rec))

    def test_the_same_folder_resumes_and_a_goal_worktree_makes_a_session_of_its_own(self):
        with self.use() as first:
            first.note_start(cli_id=UUID, folder="/w/agentwork")
        with self.use() as second:
            self.assertTrue(second.resume)
            self.assertFalse(second.made_elsewhere("/w/agentwork", "/w/agentwork"))
        with self.use() as third:
            self.assertTrue(third.made_elsewhere("/w/wt/g-1", "/w/agentwork"))
            third.create_here(foreign=True)
            self.assertEqual(third.flags, [])
            self.assertFalse(third.note_start(cli_id="aaaaaaaa-2222-3333-4444-555555555555", folder="/w/wt/g-1"))
        with self.use() as fourth:  # the agent's own session is untouched
            self.assertTrue(fourth.resume)
            self.assertFalse(fourth.made_elsewhere("/w/agentwork", "/w/agentwork"))

    def test_an_old_record_with_no_folder_counts_as_the_agents_own_folder(self):
        with self.use() as first:
            first.note_start(cli_id=UUID)
        with self.use() as second:
            self.assertTrue(second.made_elsewhere("/w/wt/g-1", "/w/agentwork"))
            self.assertFalse(second.made_elsewhere("/w/agentwork", "/w/agentwork"))


if __name__ == "__main__":
    unittest.main()
