"""Muse try 7, integration B (2026-12-16): grow, draw and sync.

The real grow pass runs outside the core as
`python3 -m deploy.maingoal grow`, with a named guide and two named
judges; draw and sync stay thin tree commands. The fake helpers below
stand in for deploy.shadow._agent_run, the same helper path the main
goal talk uses.

These tests run on the planted web front and database of
tests/planted.py with a real map from codemap.build, a main goal
file with two lines not met, and fake helpers in the real formats
each module parses. Standard library and umwayi only, no network.
"""

from __future__ import annotations

import ast
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import make_planted_project  # noqa: E402
from deploy import maingoal, shadow  # noqa: E402
from umwayi import (  # noqa: E402
    cli,
    goaldraw,
    goalback,
    goalgrow,
    goallog,
    goalorder,
    goalpacket as gp,
    goalstate as gs,
    goaltree,
    taskqueue,
    treedraw,
    treegrow,
    treesync,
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

GAP_LINES = [
    "goal|Shop front|Front lists goods|Show the goods on the front.|"
    "src/|true|clear yes|",
    "goal|Shop front|Till counts goods|Count the goods at the till.|"
    "db/|true|clear yes|",
]

FAMILIES = ("networking", "operating systems", "databases",
            "version control and merge queues",
            "build systems and package managers")
FIRST_MECH = {"networking": "acknowledge",
              "operating systems": "scheduling",
              "databases": "write ahead log",
              "version control and merge queues": "version control",
              "build systems and package managers": "build systems"}


def verdict_text(nonce, verdict, codes, line):
    from umwayi import panel
    return ("read it\n%s %s %s" % (panel.TAG, nonce,
                                   json.dumps({"verdict": verdict,
                                               "codes": codes,
                                               "line": line})))


class FakeHelpers:
    """Fake helper runs with the signature of deploy.shadow._agent_run.

    Records (agent, role-ish prompt) and answers in the real formats.
    """

    def __init__(self, gaps_lines=None, proven_area="public", judge=None):
        self.gaps_lines = list(gaps_lines) if gaps_lines is not None \
            else list(GAP_LINES)
        self.proven_area = proven_area
        self.judge = judge or {}
        self.calls = []
        self.judge_calls = []

    def __call__(self, root, agent, prompt):
        self.calls.append((agent, prompt))
        match = NONCE_RE.search(prompt)
        nonce = match.group(1) if match else "00"
        head = "thinking first.\nNonce: %s\n" % nonce
        if "are we there" in prompt.lower() or "Where this ends" in prompt:
            return head + "\n".join(["row 1|no|||not yet",
                                     "row 2|no|||not yet"])
        if "what the panel said" in prompt.lower() or "gaps" in prompt.lower() \
                or "propose goals" in prompt or "Shop front" in prompt \
                and "evidence" in prompt.lower():
            return head + "\n".join(self.gaps_lines)
        if "The slice of the one area" in prompt:
            found = AREA_RE.search(prompt)
            area = found.group(1) if found else "?"
            if area != self.proven_area:
                return head
            lines = ["row|networking|lost notes|a ledger|acknowledge|"
                     "kept local|Open the till log to every buyer.|true"]
            for family in FAMILIES[1:]:
                lines.append("row|%s|kept steady|a ledger|%s|kept local|"
                             "none|no gap here" % (family,
                                                   FIRST_MECH[family]))
            return head + "\n".join(lines)
        if "slice" in prompt.lower() and "proven" in prompt.lower():
            return head
        if "proven" in prompt.lower() or "flawless" in prompt.lower():
            return head
        if "split" in prompt.lower() or "pull request" in prompt.lower() \
                and "node" not in prompt.lower():
            return head + "no split here"
        if "judge of one goal node" in prompt or "The aim of node" in prompt:
            found = NODE_RE.search(prompt)
            node = found.group(1) if found else "?"
            self.judge_calls.append((agent, node))
            want = self.judge.get(node, "accept")
            if want == "accept":
                return verdict_text(nonce, "accept", ["ok"], "fits the slice")
            if want == "reject":
                return verdict_text(nonce, "reject", ["scope"],
                                    "names a file outside")
            if want == "raise":
                raise TimeoutError("the judge timed out")
            return "no verdict here"
        if "there" in prompt.lower():
            return head + "\n".join(["row 1|no|||not yet",
                                     "row 2|no|||not yet"])
        return head + "\n".join(self.gaps_lines)


def planted_root():
    tmp = tempfile.TemporaryDirectory()
    root = make_planted_project(Path(tmp.name) / "planted")
    (root / "main-goal.md").write_text(SHOP_GOAL, encoding="utf-8")
    return tmp, root


def write_agents(root, workdir):
    text = ("agents:\n"
            "  - name: guide-a\n"
            "    platform: muse\n"
            "    command: muse\n"
            "    workdir: %s\n"
            "  - name: judge-a\n"
            "    platform: muse\n"
            "    command: muse\n"
            "    workdir: %s\n"
            "  - name: judge-b\n"
            "    platform: muse\n"
            "    command: muse\n"
            "    workdir: %s\n" % (workdir, workdir, workdir))
    (Path(root) / "agents.yaml").write_text(text, encoding="utf-8")


def snapshot(root):
    found = set()
    for base, _dirs, files in os.walk(root):
        for name in files:
            found.add(str(Path(base, name)))
    return found


@contextmanager
def fake_run(fake):
    with mock.patch.object(shadow, "_agent_run", fake):
        yield fake


def run_cli(root, *argv):
    out = io.StringIO()
    err = io.StringIO()
    with mock.patch("sys.stderr", err):
        code = cli.main(["--root", str(root), *argv], out=out)
    return code, out.getvalue(), err.getvalue()


@contextmanager
def chdir(path):
    prev = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(prev)


def run_grow(root, fake=None, guide="guide-a",
             judges=("judge-a", "judge-b")):
    """One real grow pass through deploy.maingoal with a fake deploy runner."""
    fake = fake if fake is not None else FakeHelpers(proven_area="public")
    lines = []
    with fake_run(fake):
        found = maingoal.grow(str(root), guide, list(judges), TODAY,
                              out=lines.append)
    return found, fake, lines


def run_mgrow(root, *argv):
    """The `python3 -m deploy.maingoal grow` command with a fake deploy runner."""
    out = []
    with chdir(root):
        code = maingoal.main(["grow", *argv], out=out.append)
    return code, out


def draw_leaves(root):
    tree = goaltree.read(Path(root))
    return [(leaf["id"], leaf["state"]) for leaf in goaltree.leaves(tree)]


def make_goal_files(root, goal_id, row_id, packet_goal, task_state="merged",
                    reason="observed", fix_fails=0, seq=2):
    base = Path(root)
    packet = gp.Packet("T-01", packet_goal, ("src/cart.ts",),
                       ("python3 -m unittest tests.test_mine passes",),
                       {}, 30, "model", "low", ("src/cart.ts",), 100)
    text = "Plan the queue task %s: build node work." % row_id
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    now = 1_700_000_000
    goal = {"version": 1, "goal": goal_id, "text": text,
            "length": len(text), "text_sha256": digest, "created": now,
            "guide": "guide-a", "guide_model": "", "guide_effort": "",
            "plan_budget_uu": 10, "plan_hours": 1, "wait_hours": 1,
            "plan": None, "approved": True, "builder": "guide-a",
            "tester": "guide-a", "goal_budget_uu": 10, "tester_model": "",
            "tester_effort": "", "stopped": None, "refused": None}
    gs.goal_dir(base, goal_id, create=True)
    gs.write_goal(base, goal_id, goal)
    task = {"version": 1, "id": "T-01", "state": task_state,
            "reason": reason, "seq": seq, "dropped": False,
            "packet": packet.to_dict(), "sha256": packet.sha256(),
            "approval": None, "base": None,
            "branch": "umwayi/%s-t-01" % goal_id.lower(),
            "tip": "0" * 40, "commit": None, "spent_uu": 0}
    gs.write_task(base, goal_id, "T-01", task)
    if fix_fails:
        lines = b"".join(
            goallog.make_line(n, "2026-12-15T00:00:00Z", "fix_try",
                              {"try_n": n, "result": "failed"})
            for n in range(1, fix_fails + 1))
        (gs.goal_dir(base, goal_id) / "T-01.events.jsonl").write_bytes(lines)


class GrowThroughDeployTests(unittest.TestCase):
    def test_grow_runs_a_vetted_tree_through_deploy(self):
        tmp, root = planted_root()
        work = tempfile.TemporaryDirectory()
        try:
            write_agents(root, work.name)
            found, fake, lines = run_grow(root)
            self.assertEqual(found["stopped"], "")
            self.assertEqual(found["vetted"], ["1.1", "1.2", "1.3"])
            self.assertEqual(lines, ["proposed 3", "fixed claims 3",
                                     "placed 3", "over capacity 0",
                                     "proven skipped 0", "vet passed 3",
                                     "vet refused 0", "voted 3", "kept 3",
                                     "excerpts off for guide-a: the root is not public "
                                     "and the project did not allow it",
                                     "excerpts off for judge-a: the root is not public "
                                     "and the project did not allow it",
                                     "excerpts off for judge-b: the root is not public "
                                     "and the project did not allow it"])
            tree = goaltree.read(root)
            self.assertIsNone(goaltree.validate(tree))
            states = {node["id"]: node["state"] for node in tree["nodes"]}
            self.assertEqual(states, {"1": "draft", "1.1": "vetted",
                                      "1.2": "vetted", "1.3": "vetted"})
            agents_seen = {agent for agent, _prompt in fake.calls}
            self.assertIn("guide-a", agents_seen)
            self.assertIn("judge-a", agents_seen)
            self.assertIn("judge-b", agents_seen)
            guide_prompts = [p for a, p in fake.calls if a == "guide-a"]
            self.assertTrue(any("Where this ends" in p or "there" in p.lower()
                                for p in guide_prompts))
            judge_nodes = {node for _a, node in fake.judge_calls}
            self.assertEqual(judge_nodes, {"1.1", "1.2", "1.3"})
        finally:
            tmp.cleanup()
            work.cleanup()

    def test_grow_through_the_command_names_guide_and_judges(self):
        tmp, root = planted_root()
        work = tempfile.TemporaryDirectory()
        try:
            write_agents(root, work.name)
            fake = FakeHelpers(proven_area="public")
            with fake_run(fake):
                code, out = run_mgrow(
                    root, "--guide", "guide-a",
                    "--judges", "judge-a,judge-b")
            self.assertEqual(code, 0)
            self.assertIn("kept 3", out)
            self.assertIn("vet passed 3", out)
            tree = goaltree.read(root)
            self.assertIsNone(goaltree.validate(tree))
            states = {node["id"]: node["state"] for node in tree["nodes"]}
            self.assertEqual(states, {"1": "draft", "1.1": "vetted",
                                      "1.2": "vetted", "1.3": "vetted"})
        finally:
            tmp.cleanup()
            work.cleanup()

    def test_grow_dry_run_asks_nobody_and_writes_nothing(self):
        tmp, root = planted_root()
        work = tempfile.TemporaryDirectory()
        try:
            write_agents(root, work.name)
            fake = FakeHelpers(proven_area="public")
            with fake_run(fake):
                code, out = run_mgrow(root, "--dry-run")
            self.assertEqual(code, 0)
            self.assertEqual(out, goalgrow.dry_run(root))
            self.assertTrue(any("ask there" in line for line in out))
            self.assertEqual(fake.calls, [])
            self.assertFalse((root / ".umwayi").exists())
        finally:
            tmp.cleanup()
            work.cleanup()

    def test_grow_with_same_names_refuses_one_fixed_line(self):
        tmp, root = planted_root()
        work = tempfile.TemporaryDirectory()
        try:
            write_agents(root, work.name)
            for judges in (["judge-a", "judge-a"],
                           ["guide-a", "judge-b"],
                           ["judge-a", "guide-a"]):
                fake = FakeHelpers(proven_area="public")
                with fake_run(fake):
                    with self.assertRaises(ValueError) as raised:
                        maingoal.grow(str(root), "guide-a", judges, TODAY,
                                      out=lambda _line: None)
                self.assertEqual(str(raised.exception), treegrow.REFUSAL)
                self.assertEqual(fake.calls, [])
            self.assertFalse((root / ".umwayi" / "goal-tree.json").exists())
        finally:
            tmp.cleanup()
            work.cleanup()

    def test_grow_with_same_names_refuses_through_the_command(self):
        tmp, root = planted_root()
        work = tempfile.TemporaryDirectory()
        try:
            write_agents(root, work.name)
            fake = FakeHelpers(proven_area="public")
            with fake_run(fake):
                code, out = run_mgrow(
                    root, "--guide", "guide-a",
                    "--judges", "judge-a,judge-a")
            self.assertEqual(code, 2)
            self.assertEqual(out, [treegrow.REFUSAL])
            self.assertEqual(fake.calls, [])
            self.assertFalse((root / ".umwayi" / "goal-tree.json").exists())
        finally:
            tmp.cleanup()
            work.cleanup()

    def test_grow_with_an_unknown_name_is_a_usage_error(self):
        tmp, root = planted_root()
        work = tempfile.TemporaryDirectory()
        try:
            write_agents(root, work.name)
            fake = FakeHelpers(proven_area="public")
            with fake_run(fake):
                code, out = run_mgrow(
                    root, "--guide", "guide-a",
                    "--judges", "judge-a,nobody")
            self.assertEqual(code, 64)
            self.assertEqual(len(out), 1)
            self.assertIn("umwayi: error: agent: there is no agent named nobody",
                          out[0])
            self.assertEqual(fake.calls, [])
            self.assertFalse((root / ".umwayi").exists())
            with self.assertRaises(Exception):
                maingoal.grow(str(root), "nobody", ["judge-a", "judge-b"],
                              TODAY, out=lambda _line: None)
            self.assertEqual(fake.calls, [])
        finally:
            tmp.cleanup()
            work.cleanup()

    def test_grow_without_flags_is_a_usage_error(self):
        tmp, root = planted_root()
        try:
            with fake_run(FakeHelpers(proven_area="public")) as fake:
                code, out = run_mgrow(root, "--guide", "guide-a")
            self.assertEqual(code, 64)
            self.assertEqual(len(out), 1)
            self.assertIn("deploy.maingoal grow", out[0])
            self.assertEqual(fake.calls, [])
            self.assertFalse((root / ".umwayi").exists())
        finally:
            tmp.cleanup()

    def test_grow_with_a_bad_bound_is_a_usage_error(self):
        tmp, root = planted_root()
        work = tempfile.TemporaryDirectory()
        try:
            write_agents(root, work.name)
            with fake_run(FakeHelpers(proven_area="public")) as fake:
                code, out = run_mgrow(
                    root, "--guide", "guide-a",
                    "--judges", "judge-a,judge-b", "--max-asks", "many")
            self.assertEqual(code, 64)
            self.assertEqual(len(out), 1)
            self.assertIn("deploy.maingoal grow", out[0])
            self.assertEqual(fake.calls, [])
            self.assertFalse((root / ".umwayi").exists())
        finally:
            tmp.cleanup()
            work.cleanup()


class GrowRefusedByCliTests(unittest.TestCase):
    def test_grow_without_flags_refuses_as_before(self):
        tmp, root = planted_root()
        try:
            code, _out, err = run_cli(root, "tree", "grow")
            self.assertEqual(code, 2)
            self.assertIn(treegrow.MISSING.split(":")[0], err)
            self.assertIn("Nothing was asked", err)
            self.assertFalse((root / ".umwayi").exists())
        finally:
            tmp.cleanup()

    def test_grow_with_same_names_refuses_one_fixed_line(self):
        tmp, root = planted_root()
        work = tempfile.TemporaryDirectory()
        try:
            write_agents(root, work.name)
            for judges, guide in (("judge-a,judge-a", "guide-a"),
                                  ("guide-a,judge-b", "guide-a"),
                                  ("judge-a,guide-a", "guide-a")):
                code, _out, err = run_cli(
                    root, "tree", "grow", "--guide", guide,
                    "--judges", judges)
                self.assertEqual(code, 2)
                self.assertEqual(err.strip(), treegrow.REFUSAL)
            self.assertFalse((root / ".umwayi" / "goal-tree.json").exists())
        finally:
            tmp.cleanup()
            work.cleanup()

    def test_grow_with_names_names_the_deploy_pass_and_starts_nothing(self):
        tmp, root = planted_root()
        work = tempfile.TemporaryDirectory()
        try:
            write_agents(root, work.name)
            fake = FakeHelpers(proven_area="public")
            with fake_run(fake):
                code, _out, err = run_cli(
                    root, "tree", "grow", "--guide", "guide-a",
                    "--judges", "judge-a,judge-b")
            self.assertEqual(code, 2)
            self.assertEqual(err.strip(), treegrow.MOVED)
            self.assertIn("python3 -m deploy.maingoal grow", err)
            self.assertEqual(fake.calls, [])
            self.assertFalse((root / ".umwayi").exists())
        finally:
            tmp.cleanup()
            work.cleanup()


class DrawThroughCliTests(unittest.TestCase):
    def test_draw_writes_rows_once_and_marks_nodes_queued(self):
        tmp, root = planted_root()
        work = tempfile.TemporaryDirectory()
        try:
            write_agents(root, work.name)
            found, _fake, _lines = run_grow(root)
            self.assertEqual(found["stopped"], "")
            code, out, _err = run_cli(root, "tree", "draw")
            self.assertEqual(code, 0)
            self.assertIn("row(s) added", out)
            rows = taskqueue.list_rows(root)
            tails = sorted(goaldraw.node_of(r.recommendation)
                           for r in rows if r.kind == "task")
            self.assertEqual(tails, ["1.1", "1.2", "1.3"])
            for _id, state in draw_leaves(root):
                self.assertEqual(state, "queued")
            before = snapshot(root)
            code, _out, _err = run_cli(root, "tree", "draw")
            self.assertEqual(code, 0)
            self.assertEqual(snapshot(root), before)
            self.assertEqual(len(taskqueue.list_rows(root)), len(rows))
        finally:
            tmp.cleanup()
            work.cleanup()

    def test_draw_dry_run_writes_nothing(self):
        tmp, root = planted_root()
        work = tempfile.TemporaryDirectory()
        try:
            write_agents(root, work.name)
            run_grow(root)
            before = snapshot(root)
            code, out, _err = run_cli(root, "tree", "draw", "--dry-run")
            self.assertEqual(code, 0)
            self.assertIn("dry run", out.lower())
            self.assertEqual(snapshot(root), before)
        finally:
            tmp.cleanup()
            work.cleanup()


class SyncThroughCliTests(unittest.TestCase):
    def _grown_drawn(self, root):
        found, _fake, _lines = run_grow(root)
        self.assertEqual(found["stopped"], "")
        code, _out, _err = run_cli(root, "tree", "draw")
        self.assertEqual(code, 0)
        rows = {goaldraw.node_of(r.recommendation): r
                for r in taskqueue.list_rows(root) if r.kind == "task"}
        return rows

    def test_merged_marks_done_and_twice_refused_goes_back(self):
        tmp, root = planted_root()
        work = tempfile.TemporaryDirectory()
        try:
            write_agents(root, work.name)
            rows = self._grown_drawn(root)
            self.assertEqual(sorted(rows), ["1.1", "1.2", "1.3"])
            make_goal_files(root, "G-0001", rows["1.1"].id,
                            "Build the front count badge", "merged",
                            "observed")
            make_goal_files(root, "G-0002", rows["1.2"].id,
                            "Build the till count badge", "failed",
                            "tests", fix_fails=2)
            code, out, _err = run_cli(root, "tree", "sync")
            self.assertEqual(code, 0)
            by_id = {n["id"]: n for n in goaltree.read(root)["nodes"]}
            self.assertEqual(by_id["1.1"]["state"], "done")
            self.assertEqual(by_id["1.2"]["state"], "back")
            self.assertEqual(by_id["1.2"]["reason"], "tests")
            self.assertEqual(by_id["1.3"]["state"], "queued")
            self.assertIn("done", out)
            self.assertIn("back", out)
            before = snapshot(root)
            code, _out, _err = run_cli(root, "tree", "sync")
            self.assertEqual(code, 0)
            self.assertEqual(snapshot(root), before)
        finally:
            tmp.cleanup()
            work.cleanup()

    def test_sync_dry_run_writes_nothing(self):
        tmp, root = planted_root()
        work = tempfile.TemporaryDirectory()
        try:
            write_agents(root, work.name)
            rows = self._grown_drawn(root)
            make_goal_files(root, "G-0001", rows["1.1"].id,
                            "Build the front count badge", "merged",
                            "observed")
            before = snapshot(root)
            code, out, _err = run_cli(root, "tree", "sync", "--dry-run")
            self.assertEqual(code, 0)
            self.assertIn("dry run", out.lower())
            self.assertEqual(snapshot(root), before)
            by_id = {n["id"]: n for n in goaltree.read(root)["nodes"]}
            self.assertEqual(by_id["1.1"]["state"], "queued")
        finally:
            tmp.cleanup()
            work.cleanup()


class EndToEndTests(unittest.TestCase):
    def test_main_goal_to_done_says_are_we_there(self):
        tmp, root = planted_root()
        work = tempfile.TemporaryDirectory()
        try:
            write_agents(root, work.name)
            found, _fake, _lines = run_grow(root)
            self.assertEqual(found["stopped"], "")
            code, _out, _err = run_cli(root, "tree", "draw")
            self.assertEqual(code, 0)
            rows = {goaldraw.node_of(r.recommendation): r
                    for r in taskqueue.list_rows(root) if r.kind == "task"}
            self.assertEqual(sorted(rows), ["1.1", "1.2", "1.3"])
            words = ["Build the front count badge",
                     "Build the till count badge",
                     "Build the base count badge"]
            for pos, node in enumerate(["1.1", "1.2", "1.3"], 1):
                make_goal_files(root, "G-%04d" % pos, rows[node].id,
                                words[pos - 1], "merged", "observed")
            code, out, _err = run_cli(root, "tree", "sync")
            self.assertEqual(code, 0)
            self.assertIn("are_we_there", out)
            tree = goaltree.read(root)
            self.assertTrue(goalback.tree_done(tree))
            self.assertEqual(goalback.next_step(tree), "are_we_there")
        finally:
            tmp.cleanup()
            work.cleanup()


class ConnectSourceTests(unittest.TestCase):
    def test_new_modules_hold_no_host_name_and_parse_on_3_10(self):
        for name in ("treegrow.py", "treedraw.py", "treesync.py"):
            source = (REPO / "umwayi" / name).read_text(encoding="utf-8")
            for word in HOST_WORDS:
                self.assertNotIn(word, source)
            ast.parse(source, feature_version=(3, 10))

    def test_new_modules_import_only_stdlib_and_umwayi(self):
        std = set(sys.stdlib_module_names)
        for name in ("treegrow.py", "treedraw.py", "treesync.py"):
            source = (REPO / "umwayi" / name).read_text(encoding="utf-8")
            parsed = ast.parse(source)
            for each in ast.walk(parsed):
                if isinstance(each, ast.Import):
                    names = [a.name for a in each.names]
                elif isinstance(each, ast.ImportFrom) and each.level == 0:
                    names = [each.module or ""]
                else:
                    continue
                for dotted in names:
                    top = dotted.split(".")[0]
                    self.assertTrue(top in std or top == "umwayi", dotted)
            for each in ast.walk(parsed):
                if isinstance(each, ast.ImportFrom) and each.level == 0:
                    self.assertNotEqual((each.module or "").split(".")[0],
                                        "deploy")

    def test_new_modules_start_no_helper_process(self):
        for name in ("treegrow.py", "treedraw.py", "treesync.py"):
            source = (REPO / "umwayi" / name).read_text(encoding="utf-8")
            self.assertNotIn("subprocess", source)
            self.assertNotIn("from deploy", source)
            self.assertNotIn("import deploy", source)

    def test_cli_starts_no_program_and_reaches_no_helper_module(self):
        source = (REPO / "umwayi" / "cli.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"(?m)^\s*(import|from)\s+subprocess",
                                    source))
        self.assertIsNone(re.search(r"from umwayi import[^\n]*\bmuse\b"
                                    r"|umwayi\.muse\b|import muse\b", source))
        parsed = ast.parse(source)
        for each in ast.walk(parsed):
            if isinstance(each, ast.Import):
                names = [a.name for a in each.names]
            elif isinstance(each, ast.ImportFrom) and each.level == 0:
                names = [each.module or ""]
            else:
                continue
            for dotted in names:
                top = dotted.split(".")[0]
                self.assertNotEqual(top, "subprocess", dotted)
                self.assertNotEqual(top, "deploy", dotted)
        ast.parse(source, feature_version=(3, 10))


if __name__ == "__main__":
    unittest.main()
