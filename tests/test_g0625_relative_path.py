"""G-0625: a relative or escaping path of an OpenCode write is made absolute against the hook's cwd before the rules see it. Fakes only."""
import os
import tempfile
import unittest

from adapters.common import umwayi_gate as g
from umwayi import rules

class ResolvePath(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = os.path.realpath(self.tmp.name)
        self.wts = os.path.join(base, "worktrees")
        self.cwd = os.path.join(self.wts, "G-1-T-01")
        os.makedirs(self.cwd)
        os.makedirs(self.cwd + "-evil")
        os.makedirs(os.path.join(base, "elsewhere"))
        self.base = base

    def action(self, path, cwd="default", key="path"):
        cwd = self.cwd if cwd == "default" else cwd
        return g.generic_action("opencode", "write", {key: path, "content": "x"}, cwd)

    def inside(self, a, key="input_path"):
        return a[key].startswith(self.cwd + "/")

    def test_relative_is_inside(self):
        a = self.action("hello.txt")
        self.assertEqual(a["input_path"], os.path.join(self.cwd, "hello.txt"))
        self.assertEqual(a["input_path_given"], "hello.txt")
        self.assertTrue(self.inside(a))

    def test_dotdot_escapes_outside(self):
        for p in ("../x", "a/../../x", "../../../x", "a/b/../../../x"):
            a = self.action(p)
            self.assertEqual(a["input_path_given"], p)
            self.assertFalse(self.inside(a), p)
        self.assertTrue(self.inside(self.action("a/../x")))

    def test_absolute_outside_stays_outside(self):
        a = self.action("/etc/passwd")
        self.assertEqual(a["input_path"], os.path.realpath("/etc/passwd"))
        self.assertFalse(self.inside(a))

    def test_sibling_prefix_is_outside(self):
        a = self.action(self.cwd + "-evil/f")
        self.assertFalse(self.inside(a))
        self.assertTrue(a["input_path"].startswith(self.cwd))  # a raw startswith without the slash would pass it

    def test_symlink_out_of_worktree_is_outside(self):
        os.symlink(os.path.join(self.base, "elsewhere"), os.path.join(self.cwd, "link"))
        a = self.action("link/f.txt")
        self.assertEqual(a["input_path"], os.path.join(self.base, "elsewhere", "f.txt"))
        self.assertFalse(self.inside(a))

    def test_no_cwd_is_unchanged(self):
        for cwd in (None, "", "relative/dir", "/a/../b"):
            a = self.action("hello.txt", cwd=cwd)
            self.assertEqual(a["input_path"], "hello.txt", cwd)
            self.assertNotIn("input_path_given", a)

    def test_filepath_key_is_resolved_too(self):
        a = self.action("hello.txt", key="filePath")
        want = os.path.join(self.cwd, "hello.txt")
        self.assertEqual((a["input_path"], a["input_filePath"]), (want, want))

    def test_rule_prefix_matches_resolved_not_escape(self):
        text = ("rules:\n  - id: oc-build-write\n    title: t\n    text: t\n    cause: c\n    verdict: yes\n    matchers:\n"
                f"      platform: opencode\n      type: [tool_write]\n      input_path__prefix: {self.cwd}/\n")
        rl = rules.parse_rules(text)
        yes = rules.decide(rl, self.action("hello.txt"))
        no = rules.decide(rl, self.action("a/../../../x"))
        self.assertEqual(yes.answer, "Yes")
        self.assertNotEqual(no.answer, "Yes")

    def test_muse_action_unchanged(self):
        a = g.muse_action({"tool_name": "write", "tool_input": {"path": "h.txt", "content": "x"}, "cwd": self.cwd})
        self.assertEqual(a["path"], os.path.join(self.cwd, "h.txt"))
        self.assertEqual(a["input_path"], "h.txt")


if __name__ == "__main__":
    unittest.main()
