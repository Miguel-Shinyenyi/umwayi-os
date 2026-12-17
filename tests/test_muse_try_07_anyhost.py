"""Muse try 7, step Opt-9: a project on another branch, remote or host.

The goal flow used to name this repository's own setup everywhere:
the default branch `main`, the remote `origin`, the task branch
prefix `umwayi/` and GitHub for pull requests. A planted project on
`master`, with a remote called `upstream`, a prefix of `bot/` or no
code host at all must build from its own umwayi.json keys instead.
These tests pin the four readers of umwayi/anyproject.py: the
defaults keep this repository byte for byte, a missing file or key
reads as the default, and a present but unreadable or invalid value
refuses with one fixed line. Standard library and umwayi only.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from umwayi import anyproject  # noqa: E402


def write_config(root, payload):
    Path(root, "umwayi.json").write_text(payload, encoding="utf-8")


def write_keys(root, mapping):
    Path(root, "umwayi.json").write_text(json.dumps(mapping), encoding="utf-8")


class DefaultsTests(unittest.TestCase):
    def test_this_repository_reads_as_the_defaults(self):
        self.assertEqual(anyproject.default_branch(REPO), "main")
        self.assertEqual(anyproject.remote(REPO), "origin")
        self.assertEqual(anyproject.branch_prefix(REPO), "umwayi/")
        self.assertEqual(anyproject.host(REPO), "github")

    def test_a_missing_file_reads_as_the_defaults(self):
        self.assertEqual(anyproject.default_branch("/nonexistent-root"), "main")
        self.assertEqual(anyproject.remote("/nonexistent-root"), "origin")
        self.assertEqual(anyproject.branch_prefix("/nonexistent-root"), "umwayi/")
        self.assertEqual(anyproject.host("/nonexistent-root"), "github")

    def test_a_file_without_the_keys_reads_as_the_defaults(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            write_keys(tmp.name, {"memory_dir": "memory"})
            self.assertEqual(anyproject.default_branch(tmp.name), "main")
            self.assertEqual(anyproject.remote(tmp.name), "origin")
            self.assertEqual(anyproject.branch_prefix(tmp.name), "umwayi/")
            self.assertEqual(anyproject.host(tmp.name), "github")
        finally:
            tmp.cleanup()


class ReadersTests(unittest.TestCase):
    def test_a_planted_project_reads_its_own_setup(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            write_keys(tmp.name, {"default_branch": "master",
                                  "remote": "upstream",
                                  "branch_prefix": "bot/",
                                  "host": "none"})
            self.assertEqual(anyproject.default_branch(tmp.name), "master")
            self.assertEqual(anyproject.remote(tmp.name), "upstream")
            self.assertEqual(anyproject.branch_prefix(tmp.name), "bot/")
            self.assertEqual(anyproject.host(tmp.name), "none")
        finally:
            tmp.cleanup()

    def test_an_unreadable_file_refuses_with_the_fixed_line(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name)
            write_config(tmp.name, "not json")
            for call, line in (
                    (anyproject.default_branch, anyproject.BAD_DEFAULT_BRANCH),
                    (anyproject.remote, anyproject.BAD_REMOTE),
                    (anyproject.branch_prefix, anyproject.BAD_BRANCH_PREFIX),
                    (anyproject.host, anyproject.BAD_HOST)):
                with self.subTest(call=call.__name__):
                    with self.assertRaises(ValueError) as ctx:
                        call(root)
                    self.assertEqual(str(ctx.exception), line)
            (root / "umwayi.json").write_text('["not", "a", "dict"]', encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                anyproject.default_branch(root)
            self.assertEqual(str(ctx.exception), anyproject.BAD_DEFAULT_BRANCH)
        finally:
            tmp.cleanup()

    def test_an_invalid_value_refuses_with_the_fixed_line(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            cases = (("default_branch", "bad name!", anyproject.default_branch,
                      anyproject.BAD_DEFAULT_BRANCH),
                     ("remote", "../evil", anyproject.remote,
                      anyproject.BAD_REMOTE),
                     ("branch_prefix", "umwayi", anyproject.branch_prefix,
                      anyproject.BAD_BRANCH_PREFIX),
                     ("branch_prefix", "bot", anyproject.branch_prefix,
                      anyproject.BAD_BRANCH_PREFIX),
                     ("host", "gitlab", anyproject.host,
                      anyproject.BAD_HOST))
            for key, value, call, line in cases:
                with self.subTest(key=key, value=value):
                    write_keys(tmp.name, {key: value})
                    with self.assertRaises(ValueError) as ctx:
                        call(tmp.name)
                    self.assertEqual(str(ctx.exception), line)
        finally:
            tmp.cleanup()


class ValidatorsTests(unittest.TestCase):
    def test_good_names_pass(self):
        for value in ("main", "master", "release-2.0", "a" * 60):
            with self.subTest(value=value[:12]):
                self.assertTrue(anyproject.valid_default_branch(value))
                self.assertTrue(anyproject.valid_remote(value))
        for value in ("umwayi/", "bot/", "a/"):
            with self.subTest(value=value):
                self.assertTrue(anyproject.valid_branch_prefix(value))
        for value in ("github", "none"):
            with self.subTest(value=value):
                self.assertTrue(anyproject.valid_host(value))

    def test_bad_names_fail(self):
        for value in ("", "-main", "/main", ".main", "a..b", "a@{b}",
                      "a.lock", "a/", "a//b", "a b", "a~b", "x" * 61,
                      None, 7, ["main"]):
            with self.subTest(value=repr(value)[:20]):
                self.assertFalse(anyproject.valid_default_branch(value))
                self.assertFalse(anyproject.valid_remote(value))
        for value in ("", "umwayi", "/", "bot", "-bot/", "a..b/",
                      "x" * 60, "x" * 61, None):
            with self.subTest(value=repr(value)[:20]):
                self.assertFalse(anyproject.valid_branch_prefix(value))
        for value in ("", "gitlab", "bitbucket", "GitHub", None):
            with self.subTest(value=repr(value)[:20]):
                self.assertFalse(anyproject.valid_host(value))


if __name__ == "__main__":
    unittest.main()
