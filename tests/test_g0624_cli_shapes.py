"""G-0624: the recorded OpenCode tool call shapes, one canonical path field, and every local helper version string. Fakes only."""
import unittest

from adapters.common import umwayi_gate as g
from deploy import container

# Recorded on this Mac, OpenCode 2.3.0, `opencode run -m opencode/big-pickle --format json --auto`, 2026-12-25 (paths redacted).
RECORDED = [
    ("write", {"path": "hello.txt", "content": "hi"}),
    ("edit", {"path": "/TMP/l1/hello.txt", "oldString": "hi", "newString": "hello"}),
    ("read", {"path": "hello.txt"}),
]
# Local `NAME --version` output, 2026-12-25, and the number the pin check must read from it.
VERSIONS = [
    ("opencode", "v2.3.0", "2.3.0"), ("copilot", "GitHub Copilot CLI 1.0.128.\\nRun 'copilot update' to check for updates.", "1.0.128"),
    ("droid", "1.36.0", "1.36.0"), ("vibe", "vibe 3.2.4", "3.2.4"), ("grok", "grok 1.0.116 (d45bc0d81417)", "1.0.116"),
    ("gemini", "0.74.0", "0.74.0"), ("agy", "1.5.32", "1.5.32"), ("codex", "codex-cli 0.178.0", "0.178.0"),
    ("cursor-agent", "2026.12.15-99da7c2", "2026.12.15"),
    ("amp", "0.0.1797508834-gd564a8 (released 2026-12-17T12:00:34.000Z, 7d ago)", "0.0.1797508834"),
    ("kimi", "2.10.1", "2.10.1"),
    ("hermes", "Hermes Agent v1.0.6 (2026.9.24) · stable · local bfc3c81caa28\\nInstall directory: /x/.hermes/hermes-agent", "1.0.6"),
]


class PathKey(unittest.TestCase):
    def test_recorded_shapes_give_input_path(self):
        for tool, inp in RECORDED:
            a = g.generic_action("opencode", tool, inp)
            self.assertEqual(a["input_path"], inp["path"], tool)
            self.assertEqual(a["type"], f"tool_{tool}")

    def test_filepath_becomes_input_path_and_stays(self):
        a = g.generic_action("opencode", "write", {"filePath": "/w/a.py", "content": "x"})
        self.assertEqual(a["input_path"], "/w/a.py")
        self.assertEqual(a["input_filePath"], "/w/a.py")

    def test_other_aliases(self):
        for key in ("file_path", "filepath", "file"):
            self.assertEqual(g.generic_action("opencode", "edit", {key: "/w/b"})["input_path"], "/w/b", key)

    def test_explicit_path_is_never_replaced(self):
        a = g.generic_action("opencode", "write", {"path": "/w/ok", "filePath": "/w/other"})
        self.assertEqual((a["input_path"], a["input_filePath"]), ("/w/ok", "/w/other"))

    def test_no_path_no_field(self):
        self.assertNotIn("input_path", g.generic_action("opencode", "shell", {"command": "ls"}))


class Versions(unittest.TestCase):
    def test_every_local_version_string_parses(self):
        for name, text, want in VERSIONS:
            m = container._VERSION.search(text.replace("\\n", "\n"))
            self.assertIsNotNone(m, name)
            self.assertEqual(m.group(1), want, name)


if __name__ == "__main__":
    unittest.main()
