"""The generic stdin and stdout adapter, run as a real child process."""

import json
import time
import unittest

from tests.adapters.support import REPO, SECRET, AdapterCase

HOOK = REPO / "adapters" / "stdio" / "hook.py"
RULES = REPO / "adapters" / "stdio" / "rules.example.yaml"
CODES = {"allow": 0, "deny": 2, "ask": 3}

READ = {"tool_name": "read", "tool_input": {"path": "/p/a"}}
DEPLOY = {"tool_name": "deploy", "tool_input": {"target": "staging"}}
PROD = {"tool_name": "deploy", "tool_input": {"target": "prod-eu"}}


class StdioCase(AdapterCase):
    HOOK, RULES = HOOK, RULES

    def hook(self, payload, **kw):
        code, out, err = self.raw(payload, **kw)
        # the contract, for every run: one JSON answer whose decision matches the exit code; never exit 1
        self.assertIn(code, (0, 2, 3), f"exit {code}\n{out}\n{err}")
        answer = json.loads(out)
        self.assertEqual(CODES[answer["decision"]], code)
        self.assertIsInstance(answer["reason"], str)
        if code == 2:
            self.assertTrue(err.strip())
        self.assertNotIn(SECRET, out + err)
        self.assertNotIn("Traceback", err)
        return code, answer, err


class AnswerTests(StdioCase):
    def test_yes_no_ask(self):
        self.assertEqual(self.hook(READ)[:2], (0, {"decision": "allow", "reason": "umwayi: Yes (rule stdio-read). Reading is allowed."}))
        code, answer, _ = self.hook(PROD)
        self.assertEqual((code, answer["decision"]), (2, "deny"))
        self.assertIn("rule stdio-no-prod", answer["reason"])
        code, answer, _ = self.hook(DEPLOY)
        self.assertEqual((code, answer["decision"]), (3, "ask"))
        self.assertEqual(self.queue_rows(), [])  # it can ask, so no queue item

    def test_no_ask_platform_gets_deny_plus_one_queue_item(self):
        args = ["--root", str(self.root), "--no-ask"]
        code, answer, _ = self.hook(DEPLOY, args=args)
        self.assertEqual((code, answer["decision"]), (2, "deny"))
        self.assertEqual(answer["queue"], "Added Q-0001 (decision): The stdio platform asks first: may it do tool_deploy?")
        self.hook(DEPLOY, args=args)
        self.assertEqual(len(self.queue_rows()), 1)
        self.assertEqual(self.hook(READ, args=args)[0], 0)  # a Yes is still a Yes

    def test_the_platform_comes_from_the_command_line_not_the_input(self):
        self.assertEqual(self.hook({**READ, "platform": "something-else"})[0], 0)  # ignored
        code, _, _ = self.hook(READ, args=["--root", str(self.root), "--platform", "other"])
        self.assertEqual(code, 3)  # rules for platform stdio do not match "other": Ask me first
        for bad in ("Bad", "a b", "x" * 21, ""):
            with self.subTest(platform=bad):
                self.assertEqual(self.hook(READ, args=["--root", str(self.root), "--platform", bad])[0], 2)


class FailClosedTests(StdioCase):
    def test_broken_rules_deny(self):
        (self.root / "rules.yaml").write_text("rules: [\n")
        for p in (READ, DEPLOY, PROD):
            code, answer, _ = self.hook(p)
            self.assertEqual(code, 2)
            self.assertIn("rules.yaml could not be used", answer["reason"])

    def test_a_crash_inside_the_adapter_denies(self):
        for target in ("adapters.common.umwayi_gate:decide", "adapters.common.umwayi_gate:generic_action",
                       "adapters.common.umwayi_gate:run_check", "adapters.common.umwayi_gate:parse_args",
                       "adapters.common.umwayi_gate:add_queue_item"):
            for effect in ("crash", "interrupt"):
                with self.subTest(target=target, effect=effect):
                    args = ["--root", str(self.root), "--no-ask"]
                    code, answer, _ = self.hook(DEPLOY, args=args, fault=f"{target}:{effect}")
                    self.assertEqual((code, answer["decision"]), (2, "deny"))
                    self.assertIn("blocked by an unexpected error", answer["reason"])

    def test_a_crash_inside_umwayi_denies(self):
        for target in ("umwayi.rules:decide", "umwayi.logbook:render"):
            with self.subTest(target=target):
                self.assertEqual(self.hook(READ, fault=f"{target}:crash")[0], 2)

    def test_bad_input_and_arguments_deny(self):
        for payload in ("{bad", "", [1], {"tool_input": {}}, {"tool_name": "x", "tool_input": []}, b"\xff"):
            with self.subTest(payload=str(payload)[:20]):
                self.assertEqual(self.hook(payload)[0], 2)
        for args in ([], ["--root"], ["--root", str(self.root), "--timeout", "-1"], ["--root", str(self.root), "--yes"]):
            with self.subTest(args=args):
                self.assertEqual(self.hook(READ, args=args)[0], 2)

    def test_a_missing_root_is_refused_by_name(self):
        code, answer, err = self.hook(READ, args=["--platform", "stdio"])
        self.assertEqual(code, 2)
        self.assertIn("blocked, --root is required", answer["reason"])
        self.assertNotIn("unexpected error", err)

    def test_a_timeout_denies_in_time(self):
        start = time.monotonic()
        code, answer, _ = self.hook(READ, args=["--root", str(self.root), "--timeout", "1"], fault="umwayi.rules:load_rules:hang")
        self.assertLess(time.monotonic() - start, 10)
        self.assertEqual(code, 2)


class KillSwitchTests(StdioCase):
    def test_on_or_unknown_denies_everything(self):
        self.kill_on()
        for p in (READ, DEPLOY):
            for args in (None, ["--root", str(self.root), "--no-ask"]):
                code, answer, _ = self.hook(p, args=args)
                self.assertEqual((code, answer["decision"]), (2, "deny"))
                self.assertIn("kill switch", answer["reason"])
        self.assertEqual(self.queue_rows(), [])
        self.kill_off()
        self.assertEqual(self.hook(READ)[0], 0)
        self.kill_unknown()
        self.assertEqual(self.hook(READ)[0], 2)


class LogbookTests(StdioCase):
    def test_one_entry_per_check_and_verify_stays_ok(self):
        for n, p in enumerate([READ, DEPLOY, PROD, {"tool_name": "x", "tool_input": {"token": SECRET}}], 1):
            self.hook(p)
            self.assertEqual(len([e for e in self.entries() if e == "- Source: umwayi check"]), n)
        self.assertEqual(self.umwayi("logbook", "verify").returncode, 0)
        self.assertNotIn(SECRET, self.log.read_text())


if __name__ == "__main__":
    unittest.main()


MUSE_RULES = """
  - id: muse-write-here
    title: Muse may write in its folder
    text: Allowed.
    verdict: yes
    matchers:
      platform: muse
      type: [tool_write_file]
      cwd__prefix: {work}
      path__prefix: {work}/
  - id: muse-tests
    title: Muse may run the tests
    text: Allowed.
    verdict: yes
    matchers:
      platform: muse
      type: tool_bash
      cwd__prefix: {work}
      command__startswith: ["python3 -m unittest"]
"""


class MuseTests(StdioCase):
    """The hook input of Muse Code 1.4.28 (seen 2026-12-12): tool_name, tool_input and cwd; a write has a path relative
    to the folder. The owner, 2026-12-12: Muse builds too, so a rule must be able to hold a write inside one folder."""

    def setUp(self):
        super().setUp()
        import os
        self.work = os.path.realpath(str(self.tmp)) + "/work"
        os.makedirs(self.work + "/.muse")
        with open(self.root / "rules.yaml", "a", encoding="utf-8") as f:
            f.write(MUSE_RULES.format(work=self.work))
        self.args = ["--root", str(self.root), "--platform", "muse", "--no-ask"]

    def call(self, tool, tool_input, **more):
        return self.hook({"tool_name": tool, "tool_input": tool_input, "cwd": self.work, "hook_event_name": "PreToolUse", **more},
                         args=self.args)

    def test_a_write_inside_the_folder_is_a_yes_and_one_that_leaves_it_is_not(self):
        import os
        self.assertEqual(self.call("write_file", {"path": "a/new.txt", "content": "x"})[0], 0)
        for path in ("../out.txt", "/etc/passwd", self.work + "/../out.txt", "a/../../out.txt"):
            with self.subTest(path=path):
                self.assertEqual(self.call("write_file", {"path": path, "content": "x"})[0], 2)
        os.symlink("/tmp", self.work + "/link")  # a link out of the folder is followed before the rule is asked
        self.assertEqual(self.call("write_file", {"path": "link/out.txt", "content": "x"})[0], 2)
        self.assertEqual(self.hook({"tool_name": "write_file", "tool_input": {"path": "a.txt"}}, args=self.args)[0], 2)  # no folder

    def test_a_shell_command_is_judged_by_its_command_and_its_folder(self):
        self.assertEqual(self.call("bash", {"command": "python3 -m unittest discover", "workdir": self.work})[0], 0)
        self.assertEqual(self.call("bash", {"command": "rm -rf x", "workdir": self.work})[0], 2)
        self.assertEqual(self.call("bash", {"command": "python3 -m unittest", "workdir": "/tmp"})[0], 2)
        self.assertEqual(self.call("bash", {"command": "python3 -m unittest", "workdir": 5})[0], 2)

    def test_no_call_may_name_the_folder_of_the_hook_file(self):
        for tool, tool_input in (("write_file", {"path": ".muse/hooks.json", "content": "{}"}),
                                 ("write_file", {"path": "a/../.muse/x", "content": "{}"}),
                                 ("bash", {"command": "python3 -m unittest .muse", "workdir": self.work})):
            with self.subTest(tool_input=tool_input):
                code, answer, _ = self.call(tool, tool_input)
                self.assertEqual(code, 2)
                self.assertIn(".muse folder", answer["reason"])
        self.assertEqual(self.added_lines(), [])  # refused before any rule was asked: nothing in the logbook

    def test_the_mark_gets_one_byte_for_every_call_whatever_the_answer(self):
        import os
        mark = os.path.realpath(str(self.tmp)) + "/mark"
        args = self.args + ["--mark", mark]
        payload = {"tool_name": "write_file", "tool_input": {"path": "a.txt", "content": "x"}, "cwd": self.work}
        self.assertEqual(self.raw(payload, args=args)[0], 2)  # no mark file: the call is denied
        open(mark, "wb").close()
        self.assertEqual(self.hook(payload, args=args)[0], 0)
        self.assertEqual(self.hook({**payload, "tool_input": {"path": "../x", "content": "x"}}, args=args)[0], 2)
        self.assertEqual(os.path.getsize(mark), 2)
        self.assertEqual(self.raw(payload, args=self.args + ["--mark", "relative"])[0], 2)


class AnsweredNoTests(StdioCase):
    """Fix 4b Q-0683: an answered No row suppresses the same ask; a Yes answer, an open row and another type do not."""

    BASH = {"tool_name": "bash", "tool_input": {"command": "git status"}, "cwd": "/work"}
    WRITE = {"tool_name": "write_file", "tool_input": {"path": "notes.md"}, "cwd": "/work"}
    BASH_ROW = "The muse platform asks first: may it do tool_bash?"
    WRITE_ROW = "The muse platform asks first: may it do tool_write_file?"
    QUIET = "Already answered No: The muse platform may not do {}; nothing added"

    def setUp(self):
        super().setUp()
        with open(self.root / "rules.yaml", "a", encoding="utf-8") as f:
            f.write("  - id: allow-queue-answer\n"
                    "    title: The outside builder may answer rows\n"
                    "    text: Answering a queue row is allowed.\n"
                    "    verdict: yes\n"
                    "    matchers:\n"
                    "      type: queue_answer\n")
        self.args = ["--root", str(self.root), "--platform", "muse", "--no-ask"]

    def ask(self, payload):
        return self.hook(payload, args=self.args)

    def answer(self, row_id, text):
        from io import StringIO
        from umwayi.cli import main
        out = StringIO()
        code = main(["--root", str(self.root), "queue", "answer", row_id,
                     "--answer", text, "--revisit-if", "none"], out=out)
        self.assertEqual(code, 0, out.getvalue())

    def test_answered_no_suppresses_the_same_ask(self):
        code, answer, _ = self.ask(self.BASH)
        self.assertEqual((code, answer["queue"]), (2, f"Added Q-0001 (decision): {self.BASH_ROW}"))
        self.answer("Q-0001", "No")
        code, answer, _ = self.ask(self.BASH)
        self.assertEqual(code, 2)
        self.assertEqual(answer["queue"], self.QUIET.format("tool_bash"))
        self.assertEqual(len(self.queue_rows()), 1)

    def test_an_answer_that_begins_with_no_suppresses_too(self):
        self.ask(self.WRITE)
        self.answer("Q-0001", "No, not this folder")
        code, answer, _ = self.ask(self.WRITE)
        self.assertEqual(answer["queue"], self.QUIET.format("tool_write_file"))
        self.assertEqual(len(self.queue_rows()), 1)

    def test_open_row_still_suppresses_a_duplicate_as_today(self):
        self.ask(self.BASH)
        code, answer, _ = self.ask(self.BASH)
        self.assertEqual(answer["queue"], f"Already open, nothing added: Q-0001 (decision): {self.BASH_ROW}")
        self.assertEqual(len(self.queue_rows()), 1)

    def test_yes_answer_does_not_suppress(self):
        self.ask(self.BASH)
        self.answer("Q-0001", "Yes")
        code, answer, _ = self.ask(self.BASH)
        self.assertEqual(answer["queue"], f"Added Q-0002 (decision): {self.BASH_ROW}")
        self.assertEqual(len(self.queue_rows()), 2)

    def test_another_action_type_is_not_suppressed(self):
        self.ask(self.BASH)
        self.answer("Q-0001", "No")
        code, answer, _ = self.ask(self.WRITE)
        self.assertEqual(answer["queue"], f"Added Q-0002 (decision): {self.WRITE_ROW}")
        self.assertEqual(len(self.queue_rows()), 2)
