"""G-0704a (owner, 2026-12-26): the scoped `rm` Yes rule of G-0703a matches command text and the call's cwd only. A link made inside a task
worktree by a tool other than `ln` lets `rm link/x` delete outside it. The gate now resolves every rm argument with the links followed and
refuses a path that leaves the real task worktree, names an owner file or is in .git, .umwayi or .opencode.

Fakes only: a planted root, a planted worktree folder in a temp dir, real links, the real rules engine. No helper, no network."""
import io
import json
import os
import unittest
from pathlib import Path

from adapters.claude_code import hook as cc_hook
from adapters.common import umwayi_gate as gate
from adapters.stdio import hook as stdio_hook
from tests.test_g0703a_rm_scoped_rule import RmPlanted
from umwayi import amend, goalgit
from umwayi.rules import NO, YES


class Linked(RmPlanted):
    """A planted root with the voted rm rule, a task worktree with a real src folder, a folder outside it, and links."""

    def setUp(self):
        super().setUp()
        self.with_rule()
        self.outside = self.root / "outside"
        self.outside.mkdir()
        (self.outside / "x").write_text("keep", encoding="utf-8")
        Path(self.own, "src").mkdir(parents=True)
        Path(self.own, "src", "a.py").write_text("a", encoding="utf-8")
        os.symlink(self.outside, self.own + "/link")
        os.symlink(self.own + "/src", self.own + "/inner")  # a link to a place inside the worktree
        os.symlink(self.root / "gone", self.own + "/dangling_out")  # dangling, target outside
        os.symlink(self.own + "/nothing", self.own + "/dangling_in")  # dangling, target inside
        os.symlink(self.root / "rules.yaml", self.own + "/ruleslink")

    def action(self, command, cwd=None):
        return gate.generic_action("opencode", "shell", {"command": command}, self.own if cwd is None else cwd)

    def old_gate(self, command):  # PR 574: the rules alone
        return self.decide(self.call(command)).answer

    def new_gate(self, command, cwd=None):  # the adapter: the path check first, then the rules
        action = self.action(command, cwd)
        if gate.rm_guard(action, self.root):
            return NO
        return self.decide(json.dumps(action)).answer


class TheHole(Linked):
    def test_the_old_gate_says_yes_to_rm_through_a_link(self):  # the fault, reproduced
        for command in ("rm link/x", "rm -r link", "rm link/x link/y"):
            self.assertEqual(self.old_gate(command), YES, command)  # the matcher sees only text
        self.assertTrue((self.outside / "x").exists())

    def test_the_new_gate_refuses_it(self):
        for command in ("rm link/x", "rm -r link", "rm -rf link/", "rm link/x link/y", "rm src/a.py link/x", "rm -- link/x", "rm -f -r link",
                        "rm dangling_out", "rm ruleslink"):
            self.assertEqual(self.new_gate(command), NO, command)


class TheRestStillWorks(Linked):
    def test_inside_paths_are_still_yes(self):
        for command in ("rm src/a.py", "rm scratch.txt", "rm -r src", "rm -f src/a.py", "rm inner/a.py", "rm -r inner", "rm dangling_in", "rm -- src/a.py"):
            self.assertEqual(self.new_gate(command), YES, command)
        self.assertEqual(self.new_gate("rm a.py", cwd=self.own + "/src"), YES)
        self.assertEqual(self.new_gate("rm a.py", cwd=self.own + "/inner"), YES)  # cwd through a link that stays inside

    def test_the_guard_alone_says_none_for_inside_paths(self):
        for command in ("rm src/a.py", "rm -rf build", "rm inner/a.py", "rm dangling_in"):
            self.assertIsNone(gate.rm_guard(self.action(command), self.root), command)

    def test_owner_files_and_guard_folders_by_real_path(self):
        Path(self.own, ".git").mkdir()
        os.symlink(self.own + "/.git", self.own + "/gitlink")
        for command in ("rm .git/config", "rm gitlink/config", "rm src/rules.yaml", "rm src/Queue.md", "rm .umwayi/x", "rm .opencode/x"):
            self.assertIsNotNone(gate.rm_guard(self.action(command), self.root), command)

    def test_other_calls_and_places_are_left_to_the_rules(self):
        self.assertIsNone(gate.rm_guard(self.action("ls link"), self.root))
        self.assertIsNone(gate.rm_guard(self.action("rmdir link"), self.root))
        self.assertIsNone(gate.rm_guard({"input_command": "rm link/x"}, self.root))  # no cwd
        self.assertIsNone(gate.rm_guard(self.action("rm link/x", cwd="/tmp"), self.root))  # not a task worktree
        self.assertIsNone(gate.rm_guard(self.action("rm x", cwd=self.root.as_posix()), self.root))

    def test_a_folder_link_that_leads_out_of_the_worktrees_is_refused(self):
        os.symlink(self.outside, self.wt + "/escape")
        action = {"type": "tool_bash", "platform": "claude-code", "command": "rm x", "cwd": self.wt + "/escape"}  # the Claude Code cwd is not resolved
        self.assertIsNotNone(gate.rm_guard(action, self.root))

    def test_globs_and_unresolvable_words(self):
        for command in ("rm link/*", "rm li*/x", "rm ~/x", "rm $HOME/x", "rm 'unclosed", "rm `x`"):
            self.assertIsNotNone(gate.rm_guard(self.action(command), self.root), command)
        self.assertIsNone(gate.rm_guard(self.action("rm src/*.py"), self.root))

    def test_the_names_equal_the_owner_words_of_the_rule(self):
        self.assertEqual(set(gate.RM_GUARD_NAMES), set(amend.OWNER_WORDS))
        self.assertEqual(gate.WORKTREES_SUFFIX, goalgit.SUFFIX)


class TheAdaptersAskTheGuard(Linked):
    def run_stdio(self, command, platform="opencode"):
        data = {"tool_name": "shell", "tool_input": {"command": command}, "cwd": self.own}
        out, err = io.StringIO(), io.StringIO()
        code = stdio_hook.main(["--root", str(self.root), "--platform", platform], io.TextIOWrapper(io.BytesIO(json.dumps(data).encode())), out, err)
        return code, out.getvalue()

    def test_the_stdio_hook_denies_through_a_link_before_any_rule(self):
        code, out = self.run_stdio("rm link/x")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["decision"], "deny")
        self.assertIn("resolves outside the task worktree", json.loads(out)["reason"])
        self.assertTrue((self.outside / "x").exists())

    def test_the_muse_platform_is_guarded_too(self):
        code, out = self.run_stdio("rm link/x", platform="muse")
        self.assertEqual((code, json.loads(out)["decision"]), (2, "deny"))

    def test_the_claude_code_hook_denies(self):
        data = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "rm link/x"}, "cwd": self.own}
        out, err = io.StringIO(), io.StringIO()
        code = cc_hook.main(["--root", str(self.root)], io.TextIOWrapper(io.BytesIO(json.dumps(data).encode())), out, err)
        body = json.loads(out.getvalue())["hookSpecificOutput"]
        self.assertEqual((code, body["permissionDecision"]), (0, "deny"))
        self.assertIn("resolves outside the task worktree", body["permissionDecisionReason"])


if __name__ == "__main__":
    unittest.main()
