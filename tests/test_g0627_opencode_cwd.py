"""G-0627: the OpenCode plugin sends the session folder as `cwd`, so the hook can make a relative path absolute (G-0625).

Seen on OpenCode 2.3.0 (`opencode run --standalone` in a folder, one free model call): ctx.location.directory and
process.cwd() were both that folder; ctx.directory was absent and ctx.worktree is a service object. The plugin reads
ctx.location.directory once at setup. Fails closed: not an absolute string means no `cwd` field and no spawn folder.
Runs the real plugin under node with the test harness and a tiny hook that records its folder and input. No network.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.adapters.support import REPO
from tests.adapters.test_opencode_plugin import HARNESS, PLUGIN, TOKEN, need_node

HOOK_SRC = (
    "import json, os, sys\n"
    "raw = sys.stdin.read()\n"
    "open(sys.argv[1], 'a').write(json.dumps({'folder': os.getcwd(), 'stdin': json.loads(raw)}) + '\\n')\n"
    "print(json.dumps({'decision': 'allow'}))\n"
)


class PluginCwd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = need_node()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0627-")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name).resolve()
        self.log = self.tmp / "hook.log"
        self.hook_file = self.tmp / "hook.py"
        self.hook_file.write_text(HOOK_SRC, encoding="utf-8")
        self.folder = self.tmp / "session"
        self.folder.mkdir()

    def run_call(self, location, tool_input=None):
        options = {"hook": [sys.executable, str(self.hook_file), str(self.log)], "canary": str(self.tmp / "canary"), "token": TOKEN}
        case = {"name": "one", "options": options, "steps": [
            {"op": "setup"}, {"op": "tool", "tool": "write", "input": tool_input or {"path": "hello.txt", "content": "hi"}}]}
        if location is not None:
            case["location"] = location
        r = subprocess.run([self.node, str(HARNESS), str(PLUGIN)], input=json.dumps({"timeoutMs": None, "cases": [case]}),
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)["cases"][0]
        self.assertEqual(out["steps"][1]["outcomes"], [{"ok": True, "returned": "undefined"}])
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def test_payload_carries_cwd_and_hook_runs_in_it(self):
        (call,) = self.run_call({"directory": str(self.folder)})
        self.assertEqual(call["stdin"], {"tool_name": "write", "tool_input": {"path": "hello.txt", "content": "hi"}, "cwd": str(self.folder)})
        self.assertEqual(Path(call["folder"]).resolve(), self.folder)

    def test_missing_or_bad_directory_sends_no_cwd(self):
        bad = [None, {}, {"directory": None}, {"directory": 5}, {"directory": ""}, {"directory": "relative/dir"},
               {"directory": "a\u0000b"}, {"directory": ["/x"]}, "not an object"]
        for location in bad:
            with self.subTest(location=location):
                self.log.unlink(missing_ok=True)
                (call,) = self.run_call(location)
                self.assertEqual(sorted(call["stdin"]), ["tool_input", "tool_name"])
                self.assertNotEqual(Path(call["folder"]).resolve(), self.folder)

    def test_cwd_reaches_the_real_resolver(self):
        from adapters.common import umwayi_gate as g
        action = g.generic_action("opencode", "write", {"path": "hello.txt", "content": "x"}, str(self.folder))
        self.assertEqual(action["input_path"], str(self.folder / "hello.txt"))
        self.assertTrue(REPO.exists())


if __name__ == "__main__":
    unittest.main()
