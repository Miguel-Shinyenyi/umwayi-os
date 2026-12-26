"""Muse try 7, grow tools: save the asks, start fresh, notice a root behind main.

The real passes needed three tools. Saving the asks keeps every helper prompt and reply of a
pass, so each accept or deny of the panel can be checked later. Starting fresh backs the tree
and grow state up and resets them to the root node. The behind check reads whether the root
is behind its local origin/main ref before a pass runs.

These tests run on planted temp roots with real git and a fake helper. No network.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.planted import commit_all, make_planted_project

from deploy import maingoal
from umwayi import goaltree, growtools, panel

TODAY = "2026-12-17"
NONCE_RE = re.compile(r"Nonce: ([0-9a-f]+)")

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

GAP_LINES = [
    "goal|Shop front|Front lists goods|Show the goods on the front.|"
    "src/|true|clear yes|",
    "goal|Shop front|Till counts goods|Count the goods at the till.|"
    "db/|true|clear yes|",
]

PUBLIC_UNITS = "version: 1\npublic: true\n"


def verdict_text(nonce, verdict="accept"):
    return ("read it\n%s %s %s" % (panel.TAG, nonce,
                                   json.dumps({"verdict": verdict,
                                               "codes": ["ok"],
                                               "line": "fits the slice"})))


class FakeRun:
    """A made up helper that answers at the maingoal level, dispatching on prompt markers."""

    def __init__(self):
        self.calls = []

    def __call__(self, root, agent, prompt):
        self.calls.append((agent, prompt))
        match = NONCE_RE.search(prompt or "")
        nonce = match.group(1) if match else "00"
        head = "thinking first.\nNonce: %s\n" % nonce
        if "The aim of node" in prompt:
            return verdict_text(nonce, "accept")
        if "The slice of the one area" in prompt:
            return head
        if "Split the goal below into smaller goals" in prompt:
            return head
        if "You are the judge of this project main goal." in prompt:
            return head + "\n".join(["row 1|no|||not yet",
                                     "row 2|no|||not yet"])
        if "You propose goals of one module" in prompt:
            return head + "\n".join(GAP_LINES)
        raise AssertionError("unexpected prompt: %r" % (prompt or "")[:120])


class GrowToolsCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = make_planted_project(Path(self._tmp.name) / "planted")
        (self.root / "main-goal.md").write_text(SHOP_GOAL, encoding="utf-8")
        # G-0698: the public mark counts only for a root whose git origin is the hub or umwayi-os (umwayi/publicroot.py)
        subprocess.run(["git", "remote", "add", "origin", "https://github.com/Miguel-Shinyenyi/umwayi-os.git"], cwd=self.root, check=True)
        self.work = Path(self._tmp.name) / "work"
        self.work.mkdir()
        self.out = []
        self.fake = FakeRun()

    def write_agents(self):
        (self.root / "agents.yaml").write_text(
            "agents:\n"
            "  - name: g-guide\n    platform: claude-code\n    command: claude\n    workdir: %s\n"
            "  - name: j-one\n    platform: muse\n    command: muse\n    workdir: %s\n"
            "  - name: j-two\n    platform: opencode\n    command: opencode\n    workdir: %s\n"
            "    provider: ollama\n    model: ollama/qwen3-coder\n" % (self.work, self.work, self.work),
            encoding="utf-8")

    def mark_public(self):
        (self.root / "units.yaml").write_text(PUBLIC_UNITS, encoding="utf-8")

    def write_root_only_tree(self):
        goaltree.write(self.root, goaltree.new_tree("Shop front", "Shop work", "The aims.", ["src/"], TODAY))

    def main_here(self, argv, **kw):
        here = os.getcwd()
        os.chdir(self.root)
        try:
            return maingoal.main(argv, out=self.out.append, **kw)
        finally:
            os.chdir(here)

    def public_ready(self):
        self.write_agents()
        self.mark_public()


class SaveAsksTests(GrowToolsCase):
    def test_saved_files_are_byte_equal_and_indexed_in_order(self):
        self.public_ready()
        saved = Path(self._tmp.name) / "saves"
        code = self.main_here(["grow", "--guide", "g-guide", "--judges", "j-one,j-two",
                               "--save-asks", str(saved)], run=self.fake, today=TODAY)
        self.assertEqual(code, 0)
        self.assertTrue(self.fake.calls)
        prompts = [prompt for _, prompt in self.fake.calls]
        index = json.loads((saved / "asks.json").read_bytes().decode("utf-8"))
        self.assertEqual(len(prompts), len(index["asks"]))
        self.assertEqual([e["n"] for e in index["asks"]], list(range(1, len(prompts) + 1)))
        self.assertEqual(index["asks"][0]["role"], "there")
        for n, (agent, prompt) in enumerate(self.fake.calls, 1):
            self.assertEqual((saved / ("ask%d-prompt.txt" % n)).read_bytes(), prompt.encode("utf-8"))
            entry = index["asks"][n - 1]
            self.assertEqual(entry["agent"], agent)
            self.assertEqual(entry["when"], TODAY)
            self.assertEqual(entry["prompt_chars"], len(prompt))

    def test_roles_cover_the_pass_stages(self):
        self.public_ready()
        saved = Path(self._tmp.name) / "saves"
        self.assertEqual(self.main_here(["grow", "--guide", "g-guide", "--judges", "j-one,j-two",
                                         "--save-asks", str(saved)], run=self.fake, today=TODAY), 0)
        index = json.loads((saved / "asks.json").read_bytes().decode("utf-8"))
        roles = [e["role"] for e in index["asks"]]
        self.assertEqual(roles[0], "there")
        self.assertEqual(roles[1], "gaps")
        self.assertIn("judge", roles)

    def test_a_non_empty_dir_is_refused_and_nothing_runs(self):
        self.public_ready()
        saved = Path(self._tmp.name) / "saves"
        saved.mkdir()
        (saved / "old.txt").write_text("old", encoding="utf-8")
        code = self.main_here(["grow", "--guide", "g-guide", "--judges", "j-one,j-two",
                               "--save-asks", str(saved)], run=self.fake, today=TODAY)
        self.assertEqual(code, 2)
        self.assertIn("holds files", self.out[-1])
        self.assertEqual(self.fake.calls, [])

    def test_a_dir_inside_git_is_refused(self):
        self.public_ready()
        saved = self.root / ".git" / "saves"
        code = self.main_here(["grow", "--guide", "g-guide", "--judges", "j-one,j-two",
                               "--save-asks", str(saved)], run=self.fake, today=TODAY)
        self.assertEqual(code, 2)
        self.assertIn("inside .git", self.out[-1])
        self.assertEqual(self.fake.calls, [])

    def test_a_private_root_is_refused_without_the_excerpts_key(self):
        self.write_agents()
        saved = Path(self._tmp.name) / "saves"
        code = self.main_here(["grow", "--guide", "g-guide", "--judges", "j-one,j-two",
                               "--save-asks", str(saved)], run=self.fake, today=TODAY)
        self.assertEqual(code, 2)
        self.assertEqual(self.out[-1], growtools.SAVE_REFUSAL_PRIVATE)
        self.assertEqual(self.fake.calls, [])

    def test_a_private_root_with_excerpts_true_may_save(self):
        self.write_agents()
        (self.root / "umwayi.json").write_text(json.dumps({"excerpts": True}), encoding="utf-8")
        saved = Path(self._tmp.name) / "saves"
        code = self.main_here(["grow", "--guide", "g-guide", "--judges", "j-one,j-two",
                               "--save-asks", str(saved)], run=self.fake, today=TODAY)
        self.assertEqual(code, 0)
        self.assertTrue((saved / "asks.json").exists())

    def test_a_dir_under_the_root_that_git_does_not_ignore_is_refused(self):
        self.public_ready()
        saved = self.root / "saves"
        code = self.main_here(["grow", "--guide", "g-guide", "--judges", "j-one,j-two",
                               "--save-asks", str(saved)], run=self.fake, today=TODAY)
        self.assertEqual(code, 2)
        self.assertIn("tracked files", self.out[-1])
        self.assertEqual(self.fake.calls, [])


class SaveAsksUnitTests(unittest.TestCase):
    def test_past_200_asks_nothing_more_is_saved(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        sink = growtools.SaveAsks(str(Path(tmp.name) / "s"), TODAY)
        for _ in range(200):
            self.assertIsNotNone(sink.record("there", "g", "p", "r"))
        self.assertIsNone(sink.record("there", "g", "p", "r"))

    def test_a_file_holds_at_most_200_kib(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        sink = growtools.SaveAsks(str(Path(tmp.name) / "s"), TODAY)
        sink.record("there", "g", "p" * 300 * 1024, "r")
        self.assertEqual(len((sink.folder / "ask1-prompt.txt").read_bytes()), growtools.MAX_SAVE_FILE)


class FreshTests(GrowToolsCase):
    def write_state(self, **over):
        state = {"asked_keys": ["k"], "day": TODAY, "asked_today": 3,
                 "calls_today": 41, "proven": {}, "backlog": []}
        state.update(over)
        path = self.root / ".umwayi" / "goal-grow.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")

    def write_deep_tree(self):
        tree = goaltree.new_tree("Shop front", "Shop work", "The aims.", ["src/"], TODAY)
        tree = goaltree.add_child(tree, "1", "Front", "The front.", ["src/"], checks=["npm test"])
        goaltree.write(self.root, tree)

    def test_fresh_backs_up_resets_three_things_and_keeps_calls(self):
        self.write_state()
        self.write_deep_tree()
        self.assertEqual(maingoal._do_fresh(self.root, TODAY, self.out.append), 0)
        self.assertIn("backed up", self.out[-1])
        where = self.out[-1].rsplit(" to ", 1)[1].rstrip(".")
        self.assertTrue((Path(where) / ("%s-goal-grow.json" % Path(where).name)).exists()
                        or list(Path(self.root / ".umwayi" / "backup").glob("*-goal-grow.json")))
        state = json.loads((self.root / ".umwayi" / "goal-grow.json").read_bytes().decode("utf-8"))
        self.assertEqual(state["asked_keys"], [])
        self.assertEqual(state["asked_today"], 0)
        self.assertEqual(state["calls_today"], 41)
        tree = goaltree.read(self.root)
        self.assertEqual([n["id"] for n in tree["nodes"]], ["1"])

    def test_fresh_refuses_a_queued_leaf_and_changes_nothing(self):
        self.write_state()
        tree = goaltree.new_tree("Shop front", "Shop work", "The aims.", ["src/"], TODAY)
        tree = goaltree.add_child(tree, "1", "Front", "The front.", ["src/"], checks=["npm test"])
        tree = goaltree.set_state(tree, "1.1", "vetted")
        tree = goaltree.set_state(tree, "1.1", "queued")
        goaltree.write(self.root, tree)
        before_tree = (self.root / ".umwayi" / "goal-tree.json").read_bytes()
        before_state = (self.root / ".umwayi" / "goal-grow.json").read_bytes()
        self.assertEqual(maingoal._do_fresh(self.root, TODAY, self.out.append), 2)
        self.assertEqual(self.out[-1], growtools.FRESH_REFUSAL_BUSY)
        self.assertEqual((self.root / ".umwayi" / "goal-tree.json").read_bytes(), before_tree)
        self.assertEqual((self.root / ".umwayi" / "goal-grow.json").read_bytes(), before_state)

    def test_fresh_keeps_at_most_10_backups(self):
        self.write_state()
        self.write_root_only_tree()
        backup = self.root / ".umwayi" / "backup"
        backup.mkdir(parents=True, exist_ok=True)
        for n in range(12):
            mark = "202001010000%02dZ" % n
            (backup / (mark + "-goal-grow.json")).write_text("{}", encoding="utf-8")
            (backup / (mark + "-goal-tree.json")).write_text("{}", encoding="utf-8")
        self.assertEqual(maingoal._do_fresh(self.root, TODAY, self.out.append), 0)
        stamps = {p.name[: -len("-goal-grow.json")] for p in backup.glob("*-goal-grow.json")}
        self.assertEqual(len(stamps), 10)

    def test_keep_and_auto_reject_fresh(self):
        self.assertEqual(self.main_here(["keep", "--fresh", "--rounds", "1"]), 64)
        self.assertEqual(self.main_here(["grow", "--auto", "--fresh"]), 64)


def make_behind_clone(tmp):
    """An origin with one more commit than its clone, both on branch main."""
    origin = make_planted_project(Path(tmp) / "origin")
    (origin / "main-goal.md").write_text(SHOP_GOAL, encoding="utf-8")
    (origin / "units.yaml").write_text(PUBLIC_UNITS, encoding="utf-8")
    commit_all(origin, "add the main goal")
    subprocess.run(["git", "-C", str(origin), "branch", "-M", "main"], check=True)
    clone = Path(tmp) / "clone"
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True)
    (origin / "extra.txt").write_text("one more commit\n", encoding="utf-8")
    commit_all(origin, "one more commit")
    subprocess.run(["git", "-C", str(clone), "fetch", "-q", "origin"], check=True)
    return origin, clone


class BehindTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.out = []
        self.fake = FakeRun()

    def test_behind_count_reads_one(self):
        _, clone = make_behind_clone(self._tmp.name)
        self.assertEqual(growtools.behind_count(clone), 1)

    def test_auto_behind_runs_nothing(self):
        _, clone = make_behind_clone(self._tmp.name)
        here = os.getcwd()
        os.chdir(clone)
        try:
            code = maingoal.main(["grow", "--auto"], out=self.out.append, run=self.fake, today=TODAY)
        finally:
            os.chdir(here)
        self.assertEqual(code, 0)
        self.assertIn("behind", self.out[-1])
        self.assertIn("1 commit(s) behind", self.out[-1])
        self.assertEqual(self.fake.calls, [])

    def test_root_without_origin_ref_runs(self):
        root = make_planted_project(Path(self._tmp.name) / "planted")
        self.assertIsNone(growtools.behind_count(root))

    def test_manual_grow_prints_behind_and_still_runs(self):
        _, clone = make_behind_clone(self._tmp.name)
        work = Path(self._tmp.name) / "work"
        work.mkdir()
        (clone / "agents.yaml").write_text(
            "agents:\n"
            "  - name: g-guide\n    platform: claude-code\n    command: claude\n    workdir: %s\n"
            "  - name: j-one\n    platform: muse\n    command: muse\n    workdir: %s\n"
            "  - name: j-two\n    platform: opencode\n    command: opencode\n    workdir: %s\n"
            "    provider: ollama\n    model: ollama/qwen3-coder\n" % (work, work, work),
            encoding="utf-8")
        (clone / "units.yaml").write_text(PUBLIC_UNITS, encoding="utf-8")
        here = os.getcwd()
        os.chdir(clone)
        try:
            code = maingoal.main(["grow", "--guide", "g-guide", "--judges", "j-one,j-two"],
                                 out=self.out.append, run=self.fake, today=TODAY)
        finally:
            os.chdir(here)
        self.assertEqual(code, 0)
        self.assertTrue(any("behind" in line for line in self.out))
        self.assertTrue(self.fake.calls)


class KeepSaveTests(GrowToolsCase):
    def test_keep_saves_one_subfolder_per_round(self):
        self.public_ready()
        self.write_root_only_tree()
        saved = Path(self._tmp.name) / "saves"
        code = maingoal.keep(self.root, rounds=2, out=self.out.append, sleep=lambda s: None,
                             run=self.fake, save_asks=str(saved))
        self.assertEqual(code, 0)
        first = json.loads((saved / "round-1" / "asks.json").read_bytes().decode("utf-8"))
        self.assertTrue(first["asks"])
        self.assertTrue((saved / "round-2" / "asks.json").exists())

    def test_keep_behind_runs_no_pass(self):
        _, clone = make_behind_clone(self._tmp.name)
        # G-0698: --save-asks needs a public root: its origin must be the hub or umwayi-os (the remote refs stay, so it is still behind)
        subprocess.run(["git", "-C", str(clone), "remote", "set-url", "origin",
                        "https://github.com/Miguel-Shinyenyi/umwayi-os.git"], check=True)
        saved = Path(self._tmp.name) / "saves"
        code = maingoal.keep(clone, rounds=1, out=self.out.append, sleep=lambda s: None,
                             run=self.fake, save_asks=str(saved))
        self.assertEqual(code, 0)
        self.assertTrue(any("behind" in line for line in self.out))
        self.assertEqual(self.fake.calls, [])


if __name__ == "__main__":
    unittest.main()
