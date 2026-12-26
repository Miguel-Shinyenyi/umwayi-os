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
                        "rm dangling_out", "rm ruleslink",
                        "rm inner/a.py", "rm -r inner", "rm dangling_in", "rm src/../link/x"):  # Q-1453: any link, also one that stays inside
            self.assertEqual(self.new_gate(command), NO, command)


class TheRestStillWorks(Linked):
    def test_inside_paths_are_still_yes(self):
        for command in ("rm src/a.py", "rm scratch.txt", "rm -r src", "rm -f src/a.py", "rm -- src/a.py"):
            self.assertEqual(self.new_gate(command), YES, command)
        self.assertEqual(self.new_gate("rm a.py", cwd=self.own + "/src"), YES)
        self.assertEqual(self.new_gate("rm a.py", cwd=self.own + "/inner"), YES)  # the OpenCode cwd is resolved by the adapter: a real folder
        raw = {"type": "tool_bash", "platform": "claude-code", "command": "rm a.py", "cwd": self.own + "/inner"}  # the Claude Code cwd is raw
        self.assertIn("symbolic link", gate.rm_guard(raw, self.root))

    def test_the_guard_alone_says_none_for_inside_paths(self):
        for command in ("rm src/a.py", "rm -rf build"):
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


class EveryKindOfLink(Linked):
    """Q-1453, the cases the guide lists: a link to a parent folder, to /, to an owner file and to .git; and one that stays inside."""

    def test_the_guide_cases(self):
        Path(self.own, ".git").mkdir()
        os.symlink("..", self.own + "/up")
        os.symlink("/", self.own + "/rootlink")
        os.symlink(self.own + "/.git", self.own + "/gitlink")
        for command in ("rm up/x", "rm -r up", "rm rootlink/tmp/x", "rm -r rootlink", "rm ruleslink", "rm gitlink/config", "rm -rf gitlink",
                        "rm inner/a.py", "rm dangling_in", "rm li*/x", "rm in*/a.py"):
            self.assertEqual(self.new_gate(command), NO, command)
            self.assertIsNotNone(gate.rm_guard(self.action(command), self.root), command)
        self.assertTrue((self.outside / "x").exists())

    def test_the_reason_says_what_to_do(self):
        self.assertIn("crosses a symbolic link", gate.rm_guard(self.action("rm inner/a.py"), self.root))
        self.assertIn("real path", gate.rm_guard(self.action("rm inner/a.py"), self.root))


class TheRefusalIsALogbookRow(Linked):
    """Q-1448: a refusal writes the entry of a No rule named rm-path-guard, so the panel counts and the 5 minute swap see it."""

    def entries(self):
        from umwayi import logbook
        return [e for e in logbook.read_checked(self.root) if e.source == "umwayi check"]

    def test_the_stdio_hook_writes_one_no_row(self):
        from umwayi import goalrun
        before = len(self.entries())
        data = {"tool_name": "shell", "tool_input": {"command": "rm inner/a.py"}, "cwd": self.own}
        code = stdio_hook.main(["--root", str(self.root), "--platform", "opencode"],
                               io.TextIOWrapper(io.BytesIO(json.dumps(data).encode())), io.StringIO(), io.StringIO())
        self.assertEqual(code, 2)
        rows = self.entries()[before:]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].added, "Rule rm-path-guard gave No; action type: tool_shell; command word: rm; matched word: rm")
        self.assertNotIn("inner", rows[0].added)  # never the call text
        m = goalrun._BLOCK_ADDED.fullmatch(rows[0].added)
        self.assertEqual((m.group("rule"), m.group("answer"), m.group("hit")), ("rm-path-guard", "No", "rm"))
        self.assertEqual(goalrun.block_hit_since(self.root, 0), "rm")

    def test_the_claude_code_hook_writes_one_no_row(self):
        before = len(self.entries())
        data = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "rm link/x"}, "cwd": self.own}
        out = io.StringIO()
        cc_hook.main(["--root", str(self.root)], io.TextIOWrapper(io.BytesIO(json.dumps(data).encode())), out, io.StringIO())
        rows = self.entries()[before:]
        self.assertEqual([r.added for r in rows], ["Rule rm-path-guard gave No; action type: tool_bash; command word: rm; matched word: rm"])

    def test_an_allowed_rm_writes_no_guard_row(self):
        before = len(self.entries())
        data = {"tool_name": "shell", "tool_input": {"command": "rm src/a.py"}, "cwd": self.own}
        stdio_hook.main(["--root", str(self.root), "--platform", "opencode"],
                        io.TextIOWrapper(io.BytesIO(json.dumps(data).encode())), io.StringIO(), io.StringIO())
        self.assertFalse([r for r in self.entries()[before:] if "rm-path-guard" in r.added])


class OpenCodeExecuteIsAShellCall(Linked):
    """E37-09: the OpenCode `execute` tool (Code Mode, JavaScript in `code`) was type tool_execute: no rule of the shell chain saw it."""

    def test_execute_is_a_shell_action_with_the_code_as_command(self):
        a = gate.generic_action("opencode", "execute", {"code": "await fs.unlink('rules.yaml')"}, self.own)
        self.assertEqual((a["type"], a["input_command"], a["tool"]), ("tool_shell", "await fs.unlink('rules.yaml')", "execute"))
        self.assertEqual(gate.generic_action("opencode", "shell", {"command": "ls"})["type"], "tool_shell")
        self.assertEqual(gate.generic_action("kiro", "execute", {"code": "x"})["type"], "tool_execute")  # other platforms keep their type

    def test_a_no_rule_of_the_shell_chain_now_names_the_block(self):
        a = gate.generic_action("opencode", "execute", {"code": "await fs.unlink('rules.yaml')"}, self.own)
        d = self.decide(json.dumps(a))
        self.assertEqual((d.answer, d.rule_id), (NO, "oc-no-guard-shell"))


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
