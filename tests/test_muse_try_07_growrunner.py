"""Muse try 7, growrunner: grow --auto runs on its own, apart from the driver's loop.

Build 1: the settings of `grow --auto` come from the root itself, first non empty answer wins: the
flags `--guides` and `--panel`, the environment (UMWAYI_GUIDES and UMWAYI_PANEL), the projects file
named by `--projects` or UMWAYI_PROJECTS, the default projects file, then the root's agents.yaml. The
printed line of a pass names the source with one fixed word (flags, env, projects, agents).
Build 2: `python3 -m deploy.maingoal keep` runs a due pass every `--every` seconds until the stop file
is set, under a pid lock file; a raising round never ends it, 20 in a row do.
Build 3: the grow pass and the loop's treesync/treedraw steps take one advisory lock around each
read-modify-write of the goal tree. Build 4 (the driver half) lives in tests/test_muse_try_07_wire.py.

These tests run on the planted project of tests/planted.py with a fake helper run. Standard library
and umwayi only.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.planted import make_planted_project
from umwayi import goaltree

MODULE = "Shop"
TODAY = "2026-12-16"
MAIN_GOAL = (
    "# Shop\n\nA small shop with a cart.\n\n## Where this ends\n\n- The front lists goods for sale.\n\n"
    "## Current module\n\nShop\n\n## Shop\n\nThe web front of the shop.\n"
)
AGENTS = """agents:
  - name: g-guide
    platform: claude-code
    command: claude
    workdir: {work}
  - name: j-one
    platform: muse
    command: muse
    workdir: {work}
  - name: j-two
    platform: opencode
    command: opencode
    workdir: {work}
    provider: ollama
    model: ollama/qwen3-coder
"""
PROJECTS = {
    "version": 1,
    "projects": [
        {"id": "self", "kind": "self", "repo": "https://github.com/OWNER/umwayi-os",
         "branch_prefix": "umwayi/", "volume": "umwayi-project-self", "queue_file": "queue.md",
         "daily_cap_uu": 300, "schedule": "0 */6 * * *", "enabled": False,
         "panel": ["g-guide", "j-one", "j-two"], "guides": ["g-guide"]},
    ],
}


@contextlib.contextmanager
def no_auto_env():
    """The auto settings environment emptied (empty splits to nothing, so each level falls through)."""
    with mock.patch.dict(os.environ, {"UMWAYI_GUIDES": "", "UMWAYI_PANEL": "", "UMWAYI_PROJECTS": ""}):
        yield


class PlantedGrowCase(unittest.TestCase):
    """A planted project with a main goal, a work folder for agents.yaml, and collectors."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "planted"
        make_planted_project(self.root)
        (self.root / "main-goal.md").write_text(MAIN_GOAL, encoding="utf-8")
        self.work = Path(self._tmp.name) / "work"
        self.work.mkdir()
        self.out = []
        self.ran = []

    def write_agents(self):
        (self.root / "agents.yaml").write_text(AGENTS.format(work=str(self.work)), encoding="utf-8")

    def write_root_only_tree(self):
        goaltree.write(self.root, goaltree.new_tree(MODULE, "Shop work", "The aims.", ["src/"], TODAY))

    def fake_run(self):
        from umwayi import codemap
        files = sorted(p for a in (codemap.build(self.root).get("areas") or [])
                       for p in (f.get("path") for f in a.get("files") or ()) if isinstance(p, str))
        proof = files[0] if files else "src/cart.ts"

        def run(root, agent, prompt):
            self.ran.append(agent)
            if "The rows to judge" in prompt:
                short = "row 1|yes|%s|npm test|holds today" % proof
                return "thinking first.\n%s" % short
            return ""
        return run

    def main_here(self, argv, **kw):
        from deploy import maingoal
        here = os.getcwd()
        os.chdir(self.root)
        try:
            return maingoal.main(argv, out=self.out.append, **kw)
        finally:
            os.chdir(here)


class SettingsTests(PlantedGrowCase):
    """Build 1: where the settings of grow --auto come from."""

    def test_a_projects_file_given_by_flag_is_read(self):
        from deploy import maingoal
        path = Path(self._tmp.name) / "projects.json"
        path.write_text(json.dumps(PROJECTS), encoding="utf-8")
        self.assertEqual(maingoal._project_panel("/home/umwayi-self/root", path),
                         ("g-guide", "j-one", "j-two"))
        self.assertEqual(maingoal._project_panel("/home/umwayi-self/root"),
                         ("u-guide", "u-opencode", "u-copilot", "u-droid", "u-codex", "u-vibe", "u-agy", "u-cursor", "u-grok"))  # G-0669: u-codex and u-vibe stand in as read only judges. The shipped file: the self panel (Muse is benched by the owner's word of 2026-12-23; the two text only Bedrock names seated on 2026-12-24 were taken out again by the owner's revert)

    def test_a_named_file_seats_from_projects(self):
        from deploy import maingoal
        path = Path(self._tmp.name) / "projects.json"
        path.write_text(json.dumps(PROJECTS), encoding="utf-8")
        with no_auto_env():
            guides, panel, source = maingoal._resolve_auto("/home/umwayi-self/root", None, None, path)
        self.assertEqual((guides, panel, source),
                         (["g-guide"], ["g-guide", "j-one", "j-two"], "projects"))

    def test_auto_accepts_the_projects_flag(self):
        path = Path(self._tmp.name) / "projects.json"
        path.write_text(json.dumps(PROJECTS), encoding="utf-8")
        code = self.main_here(["grow", "--auto", "--projects", str(path)], today=TODAY)
        self.assertEqual(code, 0)
        self.assertEqual(self.out, ["Main goal: no goal tree yet. Nothing was started."])

    def test_agents_yaml_is_used_when_nothing_else_answers(self):
        from deploy import maingoal
        self.write_agents()
        with no_auto_env():
            guides, panel, source = maingoal._resolve_auto(self.root, None, None, None)
        self.assertEqual((guides, panel, source),
                         (["g-guide"], ["g-guide", "j-one", "j-two"], "agents"))

    def test_agents_yaml_runs_a_due_pass(self):
        from deploy import maingoal
        self.write_agents()
        self.write_root_only_tree()
        with no_auto_env():
            result = maingoal.grow_due(self.root, when=TODAY, run=self.fake_run(), out=self.out.append)
        self.assertTrue(result["ran"])
        self.assertEqual(result["source"], "agents")
        self.assertEqual(len(self.out), 1)
        self.assertIn("a grow pass ran (guide g-guide, judges ", self.out[0])
        self.assertIn(" from agents: ", self.out[0])

    def test_old_conditions_without_agents_still_give_no_triple(self):
        from deploy import maingoal
        from deploy import projects
        self.write_root_only_tree()
        missing = Path(self._tmp.name) / "missing.json"
        with no_auto_env(), mock.patch.object(projects, "FILE", missing):
            result = maingoal.grow_due(self.root, when=TODAY, out=self.out.append)
        self.assertEqual((result["ran"], result["word"]), (False, "no_triple"))
        self.assertEqual(self.out, ["Main goal: no guide and two judges can be taken from the project's panel. "
                                   "Nothing was started."])

    def test_new_code_reads_agents_and_runs_where_old_code_gave_no_triple(self):
        from deploy import maingoal
        from deploy import projects
        self.write_agents()
        self.write_root_only_tree()
        missing = Path(self._tmp.name) / "missing.json"
        with no_auto_env(), mock.patch.object(projects, "FILE", missing):
            result = maingoal.grow_due(self.root, when=TODAY, run=self.fake_run(), out=self.out.append)
        self.assertTrue(result["ran"])
        self.assertEqual(result["source"], "agents")

    def test_flags_beat_env_and_agents(self):
        from deploy import maingoal
        self.write_agents()
        env = {"UMWAYI_GUIDES": "e-guide", "UMWAYI_PANEL": "e-guide,e-one,e-two", "UMWAYI_PROJECTS": ""}
        with mock.patch.dict(os.environ, env):
            guides, panel, source = maingoal._resolve_auto(self.root, "f-guide", "f-guide,f-one,f-two", None)
        self.assertEqual((guides, panel, source), (["f-guide"], ["f-guide", "f-one", "f-two"], "flags"))

    def test_env_beats_agents(self):
        from deploy import maingoal
        self.write_agents()
        env = {"UMWAYI_GUIDES": "e-guide", "UMWAYI_PANEL": "e-guide,e-one,e-two", "UMWAYI_PROJECTS": ""}
        with mock.patch.dict(os.environ, env):
            guides, panel, source = maingoal._resolve_auto(self.root, None, None, None)
        self.assertEqual((guides, panel, source), (["e-guide"], ["e-guide", "e-one", "e-two"], "env"))

    def test_auto_flags_run_a_pass_from_flags(self):
        self.write_agents()
        self.write_root_only_tree()
        with no_auto_env():
            code = self.main_here(["grow", "--auto", "--guides", "g-guide",
                                   "--panel", "g-guide,j-one,j-two"], today=TODAY, run=self.fake_run())
        self.assertEqual(code, 0)
        self.assertEqual(len(self.out), 1)
        self.assertIn(" from flags: ", self.out[0])

    def test_auto_env_runs_a_pass_from_env(self):
        self.write_agents()
        self.write_root_only_tree()
        env = {"UMWAYI_GUIDES": "g-guide", "UMWAYI_PANEL": "g-guide,j-one,j-two", "UMWAYI_PROJECTS": ""}
        with mock.patch.dict(os.environ, env):
            code = self.main_here(["grow", "--auto"], today=TODAY, run=self.fake_run())
        self.assertEqual(code, 0)
        self.assertEqual(len(self.out), 1)
        self.assertIn(" from env: ", self.out[0])


class RunnerTests(PlantedGrowCase):
    """Build 2: the grow runner's lock, stop file, rounds and failure cap."""

    def noop(self, seconds):
        pass

    def lock_path(self):
        return self.root / ".umwayi" / "grow-runner.lock"

    def stop_path(self):
        return self.root / ".umwayi" / "grow-stop"

    def live_foreign_pid(self):
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        self.addCleanup(proc.terminate)
        self.addCleanup(proc.wait)
        return proc.pid

    def dead_pid(self):
        proc = subprocess.Popen([sys.executable, "-c", "pass"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        proc.wait()
        return proc.pid

    def test_a_second_runner_refuses_with_one_fixed_line_and_exit_zero(self):
        from deploy import maingoal
        pid = self.live_foreign_pid()
        self.assertTrue(maingoal._pid_alive(pid))
        self.lock_path().parent.mkdir(parents=True, exist_ok=True)
        self.lock_path().write_text("%d\n" % pid, encoding="utf-8")
        calls = []
        code = maingoal.keep(self.root, every=60, rounds=1, out=self.out.append,
                             sleep=self.noop, due=lambda: calls.append(1))
        self.assertEqual(code, 0)
        self.assertEqual(self.out, [maingoal.GROW_BUSY_LINE])
        self.assertEqual(calls, [])
        self.assertEqual(self.lock_path().read_text(encoding="utf-8"), "%d\n" % pid)

    def test_a_stale_lock_is_taken_over(self):
        from deploy import maingoal
        pid = self.dead_pid()
        self.assertFalse(maingoal._pid_alive(pid))
        self.lock_path().parent.mkdir(parents=True, exist_ok=True)
        self.lock_path().write_text("%d\n" % pid, encoding="utf-8")
        calls = []
        code = maingoal.keep(self.root, every=60, rounds=1, out=self.out.append,
                             sleep=self.noop, due=lambda: calls.append(1))
        self.assertEqual(code, 0)
        self.assertEqual(calls, [1])
        self.assertIn("Main goal: the grow runner takes over a stale lock.", self.out)
        self.assertIn("Main goal: the grow runner ends after 1 round(s).", self.out)
        self.assertFalse(self.lock_path().exists())

    def test_a_garbage_lock_is_taken_over(self):
        from deploy import maingoal
        self.lock_path().parent.mkdir(parents=True, exist_ok=True)
        self.lock_path().write_text("not-a-pid\n", encoding="utf-8")
        calls = []
        code = maingoal.keep(self.root, every=60, rounds=1, out=self.out.append,
                             sleep=self.noop, due=lambda: calls.append(1))
        self.assertEqual(code, 0)
        self.assertEqual(calls, [1])

    def test_the_stop_file_ends_the_runner_within_two_seconds_of_its_sleep(self):
        from deploy import maingoal
        calls = []
        outcome = []

        def go():
            outcome.append(maingoal.keep(self.root, every=60, rounds=None, out=self.out.append,
                                         due=lambda: calls.append(1)))

        worker = threading.Thread(target=go, daemon=True)
        worker.start()
        end = time.monotonic() + 10
        while not calls and time.monotonic() < end:
            time.sleep(0.05)
        self.assertTrue(calls, "the runner never reached its sleep")
        started = time.monotonic()
        self.stop_path().parent.mkdir(parents=True, exist_ok=True)
        self.stop_path().write_text("stop\n", encoding="utf-8")
        worker.join(timeout=10)
        wait = time.monotonic() - started
        self.assertFalse(worker.is_alive())
        self.assertEqual(outcome, [0])
        self.assertLess(wait, 2, "the stop file took too long to end the runner")
        self.assertIn("Main goal: the grow runner stops: the stop file is set.", self.out)

    def test_a_raising_round_does_not_end_the_runner(self):
        from deploy import maingoal
        calls = []

        def due():
            calls.append(1)
            if len(calls) < 3:
                raise RuntimeError("boom %d" % len(calls))

        code = maingoal.keep(self.root, every=60, rounds=4, out=self.out.append,
                             sleep=self.noop, due=due)
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 4)
        failed = [line for line in self.out if "a grow round failed" in line]
        self.assertEqual(len(failed), 2)
        self.assertIn("Main goal: the grow runner ends after 4 round(s).", self.out)

    def test_twenty_raising_rounds_in_a_row_end_the_runner(self):
        from deploy import maingoal
        calls = []

        def due():
            calls.append(1)
            raise RuntimeError("boom")

        code = maingoal.keep(self.root, every=60, rounds=None, out=self.out.append,
                             sleep=self.noop, due=due)
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 20)
        self.assertTrue(self.out[-1].startswith(maingoal.GROW_FAILS_LINE + " Last error: "))
        self.assertIn("boom", self.out[-1])

    def test_keep_refuses_a_bad_number_like_the_driver(self):
        self.assertEqual(self.main_here(["keep", "--every", "59"]), 64)
        self.assertEqual(self.out, ["usage: --every is a whole number from 60 to 86400"])
        self.assertEqual(self.main_here(["keep", "--every", "soon"]), 64)
        self.assertEqual(self.main_here(["keep", "--rounds", "0"]), 64)
        self.assertEqual(self.out[-1], "usage: --rounds is a whole number of at least 1")

    def test_stop_and_go_set_and_remove_the_stop_file(self):
        self.assertEqual(self.main_here(["stop"]), 0)
        self.assertTrue(self.stop_path().exists())
        self.assertIn("the grow stop flag is set", self.out[-1])
        self.assertEqual(self.main_here(["go"]), 0)
        self.assertFalse(self.stop_path().exists())
        self.assertIn("the grow stop flag is gone", self.out[-1])


class TreeLockTests(PlantedGrowCase):
    """Build 3: two writers under the tree lock lose no change."""

    def first_open_slot(self, tree):
        kids = {}
        for item in tree["nodes"]:
            parent = item.get("parent")
            if parent is not None:
                kids.setdefault(parent, []).append(item["id"])
        for item in tree["nodes"]:
            if item["id"].count(".") + 1 < 4 and len(kids.get(item["id"], ())) < 7:
                return item
        return None

    def test_two_threads_writing_fifty_times_each_lose_no_change(self):
        from umwayi import fsutil
        goaltree.write(self.root, goaltree.new_tree(MODULE, "Shop work", "The aims.", ["src/"], TODAY))
        errors = []

        def worker(tag):
            try:
                for n in range(50):
                    with fsutil.file_lock(goaltree.lock_path(self.root)):
                        tree = goaltree.read(self.root)
                        slot = self.first_open_slot(tree)
                        if slot is None:
                            raise AssertionError("the tree has no open slot")
                        made = goaltree.add_child(tree, slot["id"], "locked %s %d" % (tag, n),
                                                  "Grown under the tree lock.", [slot["area"][0]])
                        goaltree.write(self.root, made)
            except Exception as error:  # noqa: BLE001 the test fails below with what the thread saw
                errors.append(error)

        threads = [threading.Thread(target=worker, args=(tag,)) for tag in ("a", "b")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=120)
        self.assertEqual(errors, [])
        self.assertEqual([t.is_alive() for t in threads], [False, False])
        self.assertEqual(len(goaltree.read(self.root)["nodes"]), 101)
        self.assertTrue((self.root / ".umwayi" / "goal-tree.lock").exists())
