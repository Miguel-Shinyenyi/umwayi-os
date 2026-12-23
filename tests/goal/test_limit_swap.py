"""G-0531 (owner, 2026-12-23): when one helper reaches its usage limit, the next helper of the row goes on with the work from the
saved code map and the notes of the scribe, and nothing is lost. A builder that stops at its usage limit is replaced at once, in the
same worktree, with no wait, no counted try and no round (`_Run.limit_swap`). Fakes only: a real git root, the fake agent as a
child process, the real scribe and code map."""
import json
import os
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import runsupport as rs
from umwayi import goalfix as gf
from umwayi import goallog, goalstate as gs, logbook, roleseats, usagepause

AGENTS_MORE = """  - name: oc-build
    platform: opencode
    command: opencode
    workdir: {work}
    provider: ollama
    model: ollama/g
  - name: cx-build
    platform: codex
    command: codex
    workdir: {work}
    writes: true
"""
# The limit texts of each platform, as the CLI prints them (tests/fixtures/limit_texts.json and the routes of umwayi/routetable.py)
LIMITS = {
    "claude-code": "You've hit your limit · resets 3pm",
    "claude-epoch": "Claude AI usage limit reached|1765476000",
    "opencode": "Free usage limit reached. Connect a provider or subscribe to keep going, or switch models.",
    "line": "Agent u-x: usage limit reached",
}


def limited(text, steps=(), code=1):
    return {"steps": list(steps) + [{"print": text}, {"exit": code}], "spend": 1}


class SwapCase(rs.RunCase):
    def setUp(self):
        super().setUp()
        text = (self.root / "agents.yaml").read_text(encoding="utf-8")
        (self.root / "agents.yaml").write_text(text + AGENTS_MORE.replace("{work}", str(self.work)), encoding="utf-8")
        rs.git(self.root, "add", "agents.yaml")
        rs.git(self.root, "commit", "-q", "-m", "more agents")
        patches = [mock.patch.dict(os.environ, {"UMWAYI_SEATS": "1"}), mock.patch("umwayi.datarule.reads_user_text", return_value=True),
                   mock.patch.object(usagepause, "PAUSE_S", 7)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.prompt1 = self.root.parent / "prompt-second.txt"

    def agents_started(self):
        return [c[0][5] for c in self.children.calls]

    def pauses(self):
        return [e.added for e in logbook.read_checked(self.root) if e.source == usagepause.SOURCE]

    def events(self, goal, task="T-01"):
        return goallog.read(gs.events_path(self.root, goal, task).read_bytes())[0]

    def branch_name(self, goal, task="T-01"):
        from umwayi import goalpacket as gp
        return gp.branch_name(goal, task)

    def branch_files(self, goal):
        return rs.git(self.root, "ls-tree", "-r", "--name-only", self.branch_name(goal)).split()


class BuilderLimitTests(SwapCase):
    def second(self, steps=None):
        steps = steps if steps is not None else rs.builder_steps(files={"tests/goal/test_piece1.py": "y = 2\n"})
        return {"steps": [{"prompt_to": str(self.prompt1)}] + steps, "spend": 5}

    def test_uncommitted_work_of_the_first_builder_is_in_the_second_builders_tree_and_nothing_is_counted(self):
        goal = self.approved(1)
        first = limited(LIMITS["claude-code"], steps=[{"write": "umwayi/piece1.py", "text": "x = 1\n"}])
        out = self.run_task(goal, "T-01", [first, self.second(rs.builder_steps(files={"tests/goal/test_piece1.py": "y = 2\n"})),
                                          {"steps": rs.tester_steps(), "spend": 4}, {"steps": rs.check_steps(), "spend": 3}])
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        started = self.agents_started()
        self.assertEqual(started[0], "claude-build")
        self.assertNotEqual(started[1], "claude-build")  # a different helper took the work on
        self.assertEqual(started[1] in ("oc-build", "cx-build"), True)
        self.assertEqual(self.pauses(), [])  # no pause: nothing waited for the first helper
        self.assertEqual(gf.try_results(self.events(goal)), [])  # no try was counted
        tree = self.branch_files(goal)
        self.assertIn("umwayi/piece1.py", tree)  # the first helper's file survived
        self.assertIn("tests/goal/test_piece1.py", tree)
        prompt = self.prompt1.read_text(encoding="utf-8")
        self.assertIn("HAND OVER", prompt)
        self.assertIn("umwayi/piece1.py", prompt)  # named as left uncommitted and in the notes
        self.assertIn("Not committed yet", prompt)
        self.assertIn("Task: ", prompt)  # the same brief
        self.assertTrue(any(l.startswith("Limit swap:") for l in self.out), self.out)

    def run_swap(self, first, second=None, tester=None, hide=()):
        goal = self.approved(1)
        for name in hide:
            roleseats.mark_out(self.root, name, until=int(time.time()) + 7200)
        out = self.run_task(goal, "T-01", [first, second or self.second(), tester or {"steps": rs.tester_steps(), "spend": 4},
                                          {"steps": rs.check_steps(), "spend": 3}])
        return goal, out

    def swap_for(self, text):
        goal, out = self.run_swap(limited(text, steps=[{"write": "umwayi/piece1.py", "text": "x = 1\n"}]))
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        self.assertEqual(self.pauses(), [])
        self.assertEqual(gf.try_results(self.events(goal)), [])
        self.assertNotEqual(self.agents_started()[1], "claude-build")
        self.assertIn("umwayi/piece1.py", self.branch_files(goal))

    def test_the_claude_code_text_swaps_the_builder(self):
        self.swap_for(LIMITS["claude-code"])

    def test_the_old_claude_text_with_an_epoch_swaps_the_builder(self):
        self.swap_for(LIMITS["claude-epoch"])

    def test_the_opencode_text_swaps_the_builder(self):
        self.swap_for(LIMITS["opencode"])

    def test_the_fixed_line_that_agent_run_adds_for_a_route_cli_swaps_the_builder(self):
        self.swap_for(LIMITS["line"])

    def test_a_builder_that_committed_before_its_limit_leaves_the_commit_and_the_notes_carry_it(self):
        first = limited(LIMITS["claude-code"], steps=[{"write": "umwayi/piece1.py", "text": "x = 1\n"}, {"git": ["add", "-A"]},
                                                      {"git": ["commit", "-q", "-m", "first part"]}])
        goal, out = self.run_swap(first)
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        self.assertIn("umwayi/piece1.py", self.branch_files(goal))
        prompt = self.prompt1.read_text(encoding="utf-8")
        self.assertIn("HAND OVER", prompt)
        self.assertIn("+x = 1", prompt)  # the committed diff
        self.assertIn("umwayi/piece1.py | added", prompt.replace("  ", " "))  # the slice names the committed file
        self.assertNotIn("Not committed yet", prompt)

    def test_the_notes_of_the_first_helper_are_kept_by_the_second_scribe(self):
        first = limited(LIMITS["claude-code"], steps=[{"write": "umwayi/piece1.py", "text": "x = 1\n"}, {"print": "first helper wrote the piece"}])
        goal, out = self.run_swap(first)
        notes = Path(self.root, ".umwayi", "handover", f"{goal}-T-01", "notes.md").read_text(encoding="utf-8")
        self.assertIn("Agent: oc-build", notes)
        self.assertIn("Earlier helper claude-build", notes)
        self.assertIn("umwayi/piece1.py", notes)
        self.assertIn("first helper wrote the piece", notes)

    def test_a_helper_that_cannot_commit_gets_a_prompt_that_says_umwayi_commits_and_umwayi_commits(self):
        first = limited(LIMITS["claude-code"], steps=[{"write": "umwayi/piece1.py", "text": "x = 1\n"}])
        second = self.second([{"write": "tests/goal/test_piece1.py", "text": "y = 2\n"},
                              {"write": "docs-parts/status-log/G-0001-T-01.md", "text": rs.STATUS_PART}, {"exit": 0}])
        goal, out = self.run_swap(first, second, hide=("oc-build",))
        self.assertEqual(self.agents_started()[1], "cx-build")
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        self.assertIn("umwayi/piece1.py", self.branch_files(goal))  # the first helper's file, committed by umwayi
        self.assertNotIn("Commit your work on this branch", self.prompt1.read_text(encoding="utf-8"))

    def test_with_no_other_helper_the_old_pause_follows(self):
        first = limited(LIMITS["claude-code"], steps=[{"write": "umwayi/piece1.py", "text": "x = 1\n"}])
        goal = self.approved(1)
        for name in ("oc-build", "cx-build"):
            roleseats.mark_out(self.root, name, until=int(time.time()) + 7200)
        out = self.run_task(goal, "T-01", [first, {"steps": rs.builder_steps(), "spend": 5}, {"steps": rs.tester_steps(), "spend": 4},
                                          {"steps": rs.check_steps(), "spend": 3}])
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        self.assertEqual(len(self.pauses()), 1)
        self.assertEqual(self.agents_started()[:2], ["claude-build", "claude-build"])

    def test_the_limited_helper_is_marked_out_until_the_return_time_its_message_named(self):
        epoch = int(self.clock()) + 3 * 3600
        first = limited(f"Claude AI usage limit reached|{epoch}", steps=[{"write": "umwayi/piece1.py", "text": "x = 1\n"}])
        self.run_swap(first)
        marks = roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names")
        self.assertEqual(marks.get("claude-build"), epoch)  # not a guessed window: the time the message gave

    def test_a_tester_at_its_limit_is_replaced_by_another_tester_with_the_same_brief(self):
        b, _t, c = self.good_scripts()
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", [b, limited(LIMITS["claude-code"]), {"steps": rs.tester_steps(), "spend": 4}, c])
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        self.assertEqual(self.agents_started()[1:3], ["kiro-test", "oc-build"])
        self.assertEqual(self.pauses(), [])
        self.assertEqual(gf.try_results(self.events(goal)), [])

    def test_without_the_seats_word_the_old_pause_follows(self):
        with mock.patch.dict(os.environ, {"UMWAYI_SEATS": "0"}):
            goal = self.approved(1)
            out = self.run_task(goal, "T-01", [limited(LIMITS["claude-code"])] + self.good_scripts())
        self.assertEqual(len(self.pauses()), 1)
        self.assertEqual(self.agents_started()[:2], ["claude-build", "claude-build"])


if __name__ == "__main__":
    unittest.main()
