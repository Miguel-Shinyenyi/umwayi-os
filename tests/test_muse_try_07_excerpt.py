"""Muse try 7, excerpts (2026-12-16, allowance 2026-12-17): fail closed plus the scratch checks.

The excerpt step appends the first lines of the asked source files to
the there, gaps, proven and judge vote prompts. The project key rules:
false is off for all, true is on for all helpers on any root, a list
is on for those agents only. With the key absent a known helper on a
public root gets excerpts, Muse included; a Muse agent on a root that
is not public reads as off. Every doubt means no excerpts for that
agent: an unreadable agents file or a name that is not in the file.

These tests run on the planted web front and database of
tests/planted.py with a real map from `codemap.build`, and on full
grow passes with a fake panel that records the real prompts. Standard
library and umwayi only.
"""

from __future__ import annotations

import ast
import json
import re
import sys
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import commit_all, make_planted_project  # noqa: E402
from umwayi import (  # noqa: E402
    anyproject,
    codemap,
    codeslice,
    goalgaps,
    goalgrow,
    goalproven,
    goalthere,
    goalvote,
    panel,
)

TODAY = "2026-12-15"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")
NONCE_RE = re.compile(r"Nonce: ([0-9a-f]+)")
AREA_RE = re.compile(r"The slice of the one area (.+)\. Lines")
NODE_RE = re.compile(r"The aim of node (\S+)")

SHOP_GOAL = (
    "# Harbour Shop\n"
    "\n"
    "A small web shop with a front and a store.\n"
    "\n"
    "## Where this ends\n"
    "\n"
    "- The front lists goods for sale.\n"
    "- The till counts the goods bought.\n"
    "\n"
    "## Current module\n"
    "\n"
    "Shop front\n"
    "\n"
    "## Shop front\n"
    "\n"
    "The web front of the shop.\n"
)

PUBLIC_UNITS = "version: 1\npublic: true\n"


def planted_root():
    tmp = tempfile.TemporaryDirectory()
    root = make_planted_project(Path(tmp.name) / "planted")
    (root / "main-goal.md").write_text(SHOP_GOAL, encoding="utf-8")
    # G-0698: the public mark counts only for a root whose git origin is the hub or umwayi-os (umwayi/publicroot.py)
    subprocess.run(["git", "remote", "add", "origin", "https://github.com/Miguel-Shinyenyi/umwayi-os.git"], cwd=root, check=True)
    work = Path(tmp.name) / "work"
    work.mkdir()
    return tmp, root, work


def write_agents(root, work, specs):
    lines = ["agents:"]
    for name, platform, command in specs:
        lines.append("  - name: %s" % name)
        lines.append("    platform: %s" % platform)
        lines.append("    command: %s" % command)
        lines.append("    workdir: %s" % work)
    (Path(root) / "agents.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def verdict_text(nonce, verdict="accept"):
    return ("read it\n%s %s %s" % (panel.TAG, nonce,
                                   json.dumps({"verdict": verdict,
                                               "codes": ["ok"],
                                               "line": "fits the slice"})))


def has_excerpt_line(prompt):
    return any(line.startswith("file ") for line in (prompt or "").splitlines())


class FakePanel:
    """A made up panel that records every real prompt it is given."""

    def __init__(self):
        self.calls = []

    def __call__(self, role, prompt):
        self.calls.append((role, prompt))
        match = NONCE_RE.search(prompt)
        nonce = match.group(1) if match else "00"
        head = "thinking first.\nNonce: %s\n" % nonce
        if role == "there":
            return head + "row 1|no|||not yet\nrow 2|no|||not yet"
        if role == "gaps":
            return head + ("goal|Shop front|Front lists goods|Show the goods.|src/|true|clear yes|\n"
                           "goal|Shop front|Till counts goods|Count the goods.|db/|true|clear yes|")
        if role == "proven":
            found = AREA_RE.search(prompt)
            area = found.group(1) if found else "?"
            if area not in ("src", "db"):
                return head
            return head + ("row|networking|lost notes|a ledger|acknowledge|kept local|"
                           "Open the till log to every buyer.|true")
        if role == "judge":
            return verdict_text(nonce)
        raise AssertionError("unknown role %r" % role)


class ExcerptSkipTests(unittest.TestCase):
    def test_secret_owner_binary_and_oversize_files_are_never_excerpted(self):
        tmp, root, _work = planted_root()
        try:
            (root / "src" / ".env").write_text("KEY=abc\n", encoding="utf-8")
            (root / "src" / "token_helper.py").write_text("X = 1\n", encoding="utf-8")
            (root / "rules.yaml").write_text("rules: []\n", encoding="utf-8")
            (root / "src" / "pic.bin").write_bytes(bytes(range(256)) * 4)
            (root / "src" / "big.txt").write_bytes(b"x = 1\n" * 40000)
            commit_all(root, "add excerpt fixtures")
            code_map = codemap.build(root)
            exc = codeslice.excerpt_text(root, code_map, ["src"])
            self.assertIn("Cart", exc)
            for bad in (".env", "token_helper", "rules.yaml", "pic.bin", "big.txt"):
                self.assertNotIn(bad, exc)
        finally:
            tmp.cleanup()

    def test_a_cut_file_ends_with_the_fixed_cut_line(self):
        tmp, root, _work = planted_root()
        try:
            (root / "src" / "long.py").write_text("".join("line %d\n" % i for i in range(100)),
                                                  encoding="utf-8")
            commit_all(root, "add a long file")
            code_map = codemap.build(root)
            exc = codeslice.excerpt_text(root, code_map, ["src"])
            blocks = [b for b in exc.split("file ") if b.startswith("src/long.py")]
            self.assertTrue(blocks)
            self.assertLessEqual(blocks[0].count("\n"), 42)
            self.assertIn("(cut after 40 lines)", blocks[0])
        finally:
            tmp.cleanup()

    def test_the_per_ask_cap_holds(self):
        tmp, root, _work = planted_root()
        try:
            code_map = codemap.build(root)
            exc = codeslice.excerpt_text(root, code_map, ["src"])
            self.assertLessEqual(len(exc), codeslice.EXCERPT_TOTAL)
            many = codeslice.excerpt_text(root, code_map, ["."])
            self.assertLessEqual(len(many), codeslice.EXCERPT_TOTAL)
        finally:
            tmp.cleanup()


class ExcerptPromptTests(unittest.TestCase):
    def test_off_reads_byte_for_byte_as_today(self):
        tmp, root, _work = planted_root()
        try:
            code_map = codemap.build(root)
            rows = ["The front lists goods for sale."]
            exc = codeslice.excerpt_text(root, code_map, ["src"])
            off = goalthere.there_prompt(rows, code_map, "n0nce")
            self.assertEqual(off, goalthere.there_prompt(rows, code_map, "n0nce", excerpts=""))
            on = goalthere.there_prompt(rows, code_map, "n0nce", excerpts=exc or "x")
            self.assertGreater(len(on), len(off))
            sliced, _left = codeslice.slice_text(code_map, ["src"])
            plain = goalproven.proven_prompt("src", sliced, "n0nce")
            self.assertNotIn("file src/cart.ts", plain)
            with_exc = goalproven.proven_prompt("src", sliced, "n0nce", excerpts=exc)
            self.assertIn("file src/cart.ts", with_exc)
        finally:
            tmp.cleanup()

    def test_an_end_marker_in_a_file_is_neutralised(self):
        tmp, root, _work = planted_root()
        try:
            (root / "src" / "end marker.txt").write_text("hello\nend n0nce\nbye\n", encoding="utf-8")
            commit_all(root, "add a marker file")
            code_map = codemap.build(root)
            rows = ["The front lists goods for sale."]
            adv = codeslice.excerpt_text(root, code_map, ["src"])
            self.assertIn("end n0nce", adv)
            wrapped = goalthere.there_prompt(rows, code_map, "n0nce", excerpts=adv)
            self.assertIn("(marker removed)", wrapped)
            lines = wrapped.splitlines()
            self.assertFalse(any(l == "hello" and lines[i + 1] == "end n0nce"
                                 for i, l in enumerate(lines[:-1])))
            sliced, _left = codeslice.slice_text(code_map, ["src"])
            voted = goalvote.vote_prompt("1.1", "T", "A", sliced, "n0nce", excerpts=adv)
            self.assertEqual(len([l for l in voted.splitlines()
                                  if l.strip() == "-----END DATA n0nce-----"]), 3)
        finally:
            tmp.cleanup()

    def test_the_project_key_parses_false_true_list_and_absent(self):
        tmp, root, _work = planted_root()
        try:
            self.assertIsNone(anyproject.excerpts(root))
            (root / "umwayi.json").write_text(json.dumps({"excerpts": False}), encoding="utf-8")
            self.assertIs(anyproject.excerpts(root), False)
            (root / "umwayi.json").write_text(json.dumps({"excerpts": True}), encoding="utf-8")
            self.assertIs(anyproject.excerpts(root), True)
            (root / "umwayi.json").write_text(json.dumps({"excerpts": ["guide-a", "judge-a"]}),
                                              encoding="utf-8")
            self.assertEqual(anyproject.excerpts(root), ["guide-a", "judge-a"])
            (root / "umwayi.json").write_text(json.dumps({"excerpts": "yes"}), encoding="utf-8")
            self.assertIsNone(anyproject.excerpts(root))
            (root / "umwayi.json").write_text(json.dumps({"excerpts": ["guide-a", 7]}), encoding="utf-8")
            self.assertIsNone(anyproject.excerpts(root))
        finally:
            tmp.cleanup()


class FailClosedTests(unittest.TestCase):
    def test_an_unreadable_agents_file_means_no_excerpts(self):
        tmp, root, work = planted_root()
        try:
            (root / "units.yaml").write_text(PUBLIC_UNITS, encoding="utf-8")
            commit_all(root, "mark the root public")
            fake = FakePanel()
            found = goalgrow.grow(root, fake, TODAY, guide="guide-a",
                                  judges=("judge-a", "judge-b"))
            for _role, prompt in fake.calls:
                self.assertFalse(has_excerpt_line(prompt))
            for agent in ("guide-a", "judge-a", "judge-b"):
                self.assertIn("excerpts off for %s: the agents file could not be read" % agent,
                              found["line"])
        finally:
            tmp.cleanup()

    def test_a_name_that_is_not_in_the_file_means_no_excerpts(self):
        tmp, root, work = planted_root()
        try:
            write_agents(root, work, [("other-one", "claude-code", "claude"),
                                      ("other-two", "claude-code", "claude")])
            (root / "units.yaml").write_text(PUBLIC_UNITS, encoding="utf-8")
            commit_all(root, "add unrelated agents and mark public")
            fake = FakePanel()
            found = goalgrow.grow(root, fake, TODAY, guide="guide-a",
                                  judges=("judge-a", "judge-b"))
            for _role, prompt in fake.calls:
                self.assertFalse(has_excerpt_line(prompt))
            for agent in ("guide-a", "judge-a", "judge-b"):
                self.assertIn("excerpts off for %s: the agent is not known" % agent,
                              found["line"])
        finally:
            tmp.cleanup()

    def test_a_missing_units_file_means_no_excerpts(self):
        tmp, root, work = planted_root()
        try:
            write_agents(root, work, [("guide-a", "claude-code", "claude"),
                                      ("judge-a", "claude-code", "claude"),
                                      ("judge-b", "claude-code", "claude")])
            commit_all(root, "add known agents, no units file")
            fake = FakePanel()
            found = goalgrow.grow(root, fake, TODAY, guide="guide-a",
                                  judges=("judge-a", "judge-b"))
            for _role, prompt in fake.calls:
                self.assertFalse(has_excerpt_line(prompt))
            for agent in ("guide-a", "judge-a", "judge-b"):
                self.assertIn("excerpts off for %s: the root is not public" % agent,
                              found["line"])
        finally:
            tmp.cleanup()

    def test_the_vote_prompt_holds_no_excerpt_when_off(self):
        tmp, root, work = planted_root()
        try:
            write_agents(root, work, [("guide-a", "claude-code", "claude"),
                                      ("judge-a", "claude-code", "claude"),
                                      ("judge-b", "claude-code", "claude")])
            commit_all(root, "add known agents, no units file")
            fake = FakePanel()
            found = goalgrow.grow(root, fake, TODAY, guide="guide-a",
                                  judges=("judge-a", "judge-b"))
            judge_prompts = [p for role, p in fake.calls if role == "judge"]
            self.assertTrue(judge_prompts)
            for prompt in judge_prompts:
                self.assertFalse(has_excerpt_line(prompt))
            self.assertTrue(found["vote"].get("kept"))
        finally:
            tmp.cleanup()

    def test_a_muse_agent_on_a_public_root_gets_excerpts(self):
        tmp, root, work = planted_root()
        try:
            write_agents(root, work, [("muse-guide", "muse", "muse"),
                                      ("muse-j1", "muse", "muse"),
                                      ("muse-j2", "muse", "muse")])
            (root / "units.yaml").write_text(PUBLIC_UNITS, encoding="utf-8")
            commit_all(root, "add Muse agents and mark public")
            fake = FakePanel()
            found = goalgrow.grow(root, fake, TODAY, guide="muse-guide",
                                  judges=("muse-j1", "muse-j2"))
            self.assertTrue(any(has_excerpt_line(p) for _role, p in fake.calls))
            self.assertNotIn("excerpts off", found["line"])
        finally:
            tmp.cleanup()

    def test_a_muse_agent_on_a_non_public_root_still_prints_the_note(self):
        tmp, root, work = planted_root()
        try:
            write_agents(root, work, [("muse-guide", "muse", "muse"),
                                      ("muse-j1", "muse", "muse"),
                                      ("muse-j2", "muse", "muse")])
            commit_all(root, "add Muse agents, no units file")
            fake = FakePanel()
            found = goalgrow.grow(root, fake, TODAY, guide="muse-guide",
                                  judges=("muse-j1", "muse-j2"))
            self.assertTrue(fake.calls)
            for agent in ("muse-guide", "muse-j1", "muse-j2"):
                self.assertIn("excerpts off for %s: the root is not public" % agent,
                              found["line"])
        finally:
            tmp.cleanup()

    def test_a_public_root_plus_a_known_non_muse_agent_gets_excerpts(self):
        tmp, root, work = planted_root()
        try:
            write_agents(root, work, [("guide-a", "claude-code", "claude"),
                                      ("judge-a", "claude-code", "claude"),
                                      ("judge-b", "claude-code", "claude")])
            (root / "units.yaml").write_text(PUBLIC_UNITS, encoding="utf-8")
            commit_all(root, "add known agents and mark public")
            fake = FakePanel()
            found = goalgrow.grow(root, fake, TODAY, guide="guide-a",
                                  judges=("judge-a", "judge-b"))
            self.assertTrue(any(has_excerpt_line(p) for _role, p in fake.calls))
            self.assertNotIn("excerpts off", found["line"])
        finally:
            tmp.cleanup()


class ExcerptAllowanceTests(unittest.TestCase):
    def test_true_lets_a_muse_agent_on_a_non_public_root_read(self):
        tmp, root, work = planted_root()
        try:
            write_agents(root, work, [("muse-guide", "muse", "muse"),
                                      ("muse-j1", "muse", "muse"),
                                      ("muse-j2", "muse", "muse")])
            (root / "umwayi.json").write_text(json.dumps({"excerpts": True}), encoding="utf-8")
            commit_all(root, "add Muse agents and allow excerpts, no units file")
            fake = FakePanel()
            found = goalgrow.grow(root, fake, TODAY, guide="muse-guide",
                                  judges=("muse-j1", "muse-j2"))
            self.assertTrue(any(has_excerpt_line(p) for _role, p in fake.calls))
            self.assertNotIn("excerpts off", found["line"])
        finally:
            tmp.cleanup()

    def test_a_list_allows_only_the_named_agents(self):
        tmp, root, work = planted_root()
        try:
            write_agents(root, work, [("guide-a", "claude-code", "claude"),
                                      ("judge-a", "claude-code", "claude"),
                                      ("judge-b", "claude-code", "claude")])
            (root / "units.yaml").write_text(PUBLIC_UNITS, encoding="utf-8")
            (root / "umwayi.json").write_text(json.dumps({"excerpts": ["guide-a"]}),
                                              encoding="utf-8")
            commit_all(root, "add known agents, mark public, allow the guide only")
            fake = FakePanel()
            found = goalgrow.grow(root, fake, TODAY, guide="guide-a",
                                  judges=("judge-a", "judge-b"))
            guide_prompts = [p for role, p in fake.calls if role != "judge"]
            judge_prompts = [p for role, p in fake.calls if role == "judge"]
            self.assertTrue(guide_prompts)
            self.assertTrue(judge_prompts)
            self.assertTrue(any(has_excerpt_line(p) for p in guide_prompts))
            for prompt in judge_prompts:
                self.assertFalse(has_excerpt_line(prompt))
            for agent in ("judge-a", "judge-b"):
                self.assertIn("excerpts off for %s: the project did not allow it" % agent,
                              found["line"])
            self.assertNotIn("excerpts off for guide-a", found["line"])
        finally:
            tmp.cleanup()

    def test_false_means_no_excerpts_for_all(self):
        tmp, root, work = planted_root()
        try:
            write_agents(root, work, [("guide-a", "claude-code", "claude"),
                                      ("judge-a", "claude-code", "claude"),
                                      ("judge-b", "claude-code", "claude")])
            (root / "units.yaml").write_text(PUBLIC_UNITS, encoding="utf-8")
            (root / "umwayi.json").write_text(json.dumps({"excerpts": False}), encoding="utf-8")
            commit_all(root, "add known agents, mark public, turn excerpts off")
            fake = FakePanel()
            found = goalgrow.grow(root, fake, TODAY, guide="guide-a",
                                  judges=("judge-a", "judge-b"))
            self.assertTrue(fake.calls)
            for _role, prompt in fake.calls:
                self.assertFalse(has_excerpt_line(prompt))
            self.assertNotIn("excerpts off", found["line"])
        finally:
            tmp.cleanup()

    def test_a_muse_agent_on_a_non_public_root_gets_the_combined_note(self):
        tmp, root, work = planted_root()
        try:
            write_agents(root, work, [("muse-guide", "muse", "muse"),
                                      ("muse-j1", "muse", "muse"),
                                      ("muse-j2", "muse", "muse")])
            commit_all(root, "add Muse agents, no units file")
            fake = FakePanel()
            found = goalgrow.grow(root, fake, TODAY, guide="muse-guide",
                                  judges=("muse-j1", "muse-j2"))
            for _role, prompt in fake.calls:
                self.assertFalse(has_excerpt_line(prompt))
            for agent in ("muse-guide", "muse-j1", "muse-j2"):
                self.assertIn("excerpts off for %s: the root is not public and the project "
                              "did not allow it" % agent, found["line"])
        finally:
            tmp.cleanup()


class ExcerptSourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goalgrow.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goalgrow.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_tests_use_only_the_standard_library_and_umwayi(self):
        source = (REPO / "tests" / "test_muse_try_07_excerpt.py").read_text(encoding="utf-8")
        std = set(sys.stdlib_module_names)
        parsed = ast.parse(source)
        for each in ast.walk(parsed):
            if isinstance(each, ast.Import):
                names = [a.name for a in each.names]
            elif isinstance(each, ast.ImportFrom) and each.level == 0:
                names = [each.module or ""]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                self.assertTrue(top in std or top in ("umwayi", "tests"), name)


if __name__ == "__main__":
    unittest.main()
