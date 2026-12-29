"""N10 (owner: the code map says what files and functions do, how they interact and the flow, so loops get context).

Call graph, ordered phases, data files, the callers in a task slice, the head stamp that rebuilds a stale map, and the trim of
the run history. Planted tiny git repos and the real tree; no model, no network."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from umwayi import codegraph, codemap, goalfix, orient  # noqa: E402

ENV = {"UMWAYI_ORIENT": "1"}
CORE = '''"""Core."""
STATE = "merge-wait.json"

def _wait(n):
    return n

def save(root):
    p = root / ".umwayi" / "run-log.jsonl"
    p.write_text("x")

def load(root):
    return (root / ".umwayi" / "run-log.jsonl").read_text()

def put(root):
    (root / STATE).write_text("{}")

def get(root):
    return (root / STATE).read_text()

def plain(a):
    b = len(a)
    a.strip()
    return max(b, 1)
'''
USER = '''"""User."""
from pkg import core

def go(root):
    core._wait(1)
    core.save(root)
    return core.load(root)

class Lane:
    def step(self):
        return core._wait(2)
'''
TABLE = (("start", "pkg/user.py", "go", "go"), ("lane", "pkg/user.py", "Lane.step", "step"), ("gone", "pkg/none.py", "x", "x"))


def plant():
    root = Path(tempfile.mkdtemp())
    git = ["git", "-c", "user.email=t@t", "-c", "user.name=t", "-C", str(root)]
    subprocess.run(git + ["init", "-q"], check=True)
    (root / "pkg").mkdir()
    (root / "pkg" / "core.py").write_text(CORE)
    (root / "pkg" / "user.py").write_text(USER)
    subprocess.run(git + ["add", "."], check=True)
    subprocess.run(git + ["commit", "-qm", "x"], check=True)
    return root


def write_map(root, record):
    path = codemap.record_path(root)
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(record), encoding="utf-8")


class GraphTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = plant()
        cls.record = codemap.build(cls.root, phases=TABLE)

    def test_no_def_keeps_only_a_weak_calls_summary(self):
        entry = next(f for a in self.record["areas"] for f in a["files"] if f["path"] == "pkg/core.py")
        plain = next(d for d in entry["defs"] if d[1] == "plain")
        self.assertEqual(plain[3], "plain: calls len, strip, max")
        self.assertEqual(next(d for d in entry["defs"] if d[1] == "_wait")[3], "wait")  # no calls: the name as words

    def test_callers_and_callees(self):
        graph = self.record["callgraph"]
        self.assertEqual(graph["callers"]["pkg/core.py:_wait"], ["pkg/user.py:Lane.step", "pkg/user.py:go"])
        self.assertEqual(codegraph.callees_of(graph, "pkg/user.py:go"), ["pkg/core.py:_wait", "pkg/core.py:load", "pkg/core.py:save"])
        lines = codemap_lines(self.root, "_wait")
        self.assertEqual(lines[0], "pkg/core.py:_wait called by: pkg/user.py:Lane.step, pkg/user.py:go")

    def test_a_shared_name_is_not_followed(self):
        by = {"a.py": codegraph.analyze("a.py", "def run():\n    pass\n"), "b.py": codegraph.analyze("b.py", "def run():\n    pass\n"),
              "c.py": codegraph.analyze("c.py", "def run():\n    pass\n"), "d.py": codegraph.analyze("d.py", "def run():\n    pass\n"),
              "e.py": codegraph.analyze("e.py", "def go():\n    run()\n")}
        self.assertEqual(codegraph.callgraph(by, set())["callers"], {})

    def test_the_graph_is_capped(self):
        text = "\n".join("def f%d():\n    pass\n" % i for i in range(30)) + "def g():\n" + "".join("    f%d()\n" % i for i in range(30))
        old = codegraph.GRAPH_TARGETS
        codegraph.GRAPH_TARGETS = 5
        try:
            graph = codegraph.callgraph({"x.py": codegraph.analyze("x.py", text)}, set())
        finally:
            codegraph.GRAPH_TARGETS = old
        self.assertEqual(len(graph["callers"]), 5)
        self.assertTrue(graph["capped"])

    def test_data_files_say_who_writes_and_who_reads(self):
        data = self.record["data_files"]
        self.assertEqual(data[".umwayi/run-log.jsonl"]["written_by"], ["pkg/core.py:save"])
        self.assertEqual(data[".umwayi/run-log.jsonl"]["read_by"], ["pkg/core.py:load"])
        self.assertEqual(data["merge-wait.json"]["written_by"], ["pkg/core.py:put"])
        self.assertEqual(data["merge-wait.json"]["read_by"], ["pkg/core.py:get"])

    def test_phases_keep_the_rows_that_exist_in_order(self):
        rows = self.record["flow"]["phases"]
        self.assertEqual([(r["n"], r["phase"], r["function"]) for r in rows], [(1, "start", "go"), (2, "lane", "Lane.step")])
        self.assertEqual(codegraph.phase_lines(rows), ["1. start: pkg/user.py go", "2. lane: pkg/user.py Lane.step"])

    def test_every_phase_of_this_project_names_a_real_def(self):
        analysed = {}
        for _phase, rel, _qual, _does in orient.PHASES:
            analysed[rel] = codegraph.analyze(rel, (REPO / rel).read_text(encoding="utf-8"))
        got = codegraph.phases(analysed, orient.PHASES)
        self.assertEqual(len(got), len(orient.PHASES), [p[0] for p in orient.PHASES if p[0] not in {g["phase"] for g in got}])
        self.assertEqual((REPO / "umwayi" / "orient.py").read_text(encoding="utf-8").count("deploy/driver.py"), 1)  # named once, by DRIVER


def codemap_lines(root, name):
    write_map(root, codemap.build(root, phases=TABLE))
    return codemap.callers_lines(root, name)


class SliceTest(unittest.TestCase):
    def test_the_slice_names_callers_and_stays_in_the_cap(self):
        root = plant()
        write_map(root, codemap.build(root, phases=TABLE))
        text = orient.task_slice(root, ("pkg/core.py", "pkg/user.py"), ENV)
        self.assertIn("callers of _wait: pkg/user.py:Lane.step, pkg/user.py:go", text)
        self.assertIn("phase start: go in pkg/user.py", text)
        self.assertLessEqual(len(text), orient.SLICE_CAP)
        tight = orient.task_slice(root, ("pkg/core.py",), {**ENV, orient.ENV_SLICE: "330"})
        self.assertLessEqual(len(tight), 330)
        self.assertIn("pkg/core.py", tight)

    def test_a_map_without_a_graph_still_gives_the_old_slice(self):
        root = plant()
        record = codemap.build(root)
        record.pop("callgraph")
        record["flow"].pop("phases")
        write_map(root, record)
        text = orient.task_slice(root, ("pkg/core.py",), ENV)
        self.assertIn("imported_by: pkg/user.py", text)
        self.assertNotIn("callers of", text)

    def test_the_orientation_lists_the_phases(self):
        root = plant()
        write_map(root, codemap.build(root, phases=TABLE))
        text = orient._map_text(root, None, 8000)
        self.assertIn("Run phases in order", text)
        self.assertIn("1. start: pkg/user.py go", text)


class HeadStampTest(unittest.TestCase):
    def test_a_moved_head_builds_the_map_again_in_the_same_process(self):
        root = plant()
        orient._MAP_BUILT.discard(str(root))
        built = []
        build = lambda r: (built.append(1), codemap.build(r))[1]  # noqa: E731
        self.assertTrue(orient.ensure_map(root, build=build, environ=ENV))
        self.assertFalse(orient.ensure_map(root, build=build, environ=ENV))  # same head: once
        (root / "pkg" / "new.py").write_text("def n():\n    pass\n")
        git = ["git", "-c", "user.email=t@t", "-c", "user.name=t", "-C", str(root)]
        subprocess.run(git + ["add", "."], check=True)
        subprocess.run(git + ["commit", "-qm", "two"], check=True)
        self.assertTrue(orient.ensure_map(root, build=build, environ=ENV))  # a merge moved the head
        self.assertEqual(len(built), 2)
        self.assertIn("pkg/new.py", orient._slice_files(root))

    def test_the_stamp_reads_a_linked_worktree_and_a_plain_folder(self):
        root = plant()
        first = orient.head_signature(root)
        self.assertTrue(first.startswith("ref: refs/heads/"))
        wt = Path(tempfile.mkdtemp()) / "wt"
        git = ["git", "-c", "user.email=t@t", "-c", "user.name=t", "-C", str(root)]
        subprocess.run(git + ["worktree", "add", "-q", "-b", "side", str(wt)], check=True)
        self.assertIn("refs/heads/side", orient.head_signature(wt))
        plain = Path(tempfile.mkdtemp())
        one = orient.head_signature(plain)
        (plain / "a").write_text("x")
        self.assertNotEqual(one, orient.head_signature(plain))


class HistoryTrimTest(unittest.TestCase):
    def test_the_history_is_cut_to_the_last_400_past_800(self):
        root = Path(tempfile.mkdtemp())
        for i in range(goalfix.HISTORY_TRIM_AT + 1):
            goalfix.note_history(root, "build", 500 + i % 7)
        lines = (root / goalfix.HISTORY_FILE).read_text().splitlines()
        self.assertEqual(len(lines), goalfix.HISTORY_TRIM_TO)
        self.assertTrue(all(json.loads(x)["k"] == "build" for x in lines))
        self.assertEqual(len(goalfix.read_history(root)), goalfix.HISTORY_KEEP)

    def test_a_short_history_is_left_alone(self):
        root = Path(tempfile.mkdtemp())
        for _ in range(50):
            goalfix.note_history(root, "fix", 600)
        self.assertEqual(len((root / goalfix.HISTORY_FILE).read_text().splitlines()), 50)

    def test_concurrent_appends_lose_no_line_across_a_trim(self):
        root = Path(tempfile.mkdtemp())
        for _ in range(goalfix.HISTORY_TRIM_AT - 40):
            goalfix.note_history(root, "build", 1)

        def lane(n):
            for _ in range(60):
                goalfix.note_history(root, "fix", n)
        threads = [threading.Thread(target=lane, args=(i + 2,)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        lines = [json.loads(x) for x in (root / goalfix.HISTORY_FILE).read_text().splitlines()]
        self.assertLessEqual(len(lines), goalfix.HISTORY_TRIM_AT)
        self.assertGreaterEqual(len(lines), goalfix.HISTORY_TRIM_TO)
        tail = [x["s"] for x in lines if x["k"] == "fix"]
        self.assertEqual(len(tail), len([s for s in tail if s in (2, 3, 4, 5)]))  # every line whole and valid
        self.assertEqual(len(tail), 240)  # the newest 240 fix lines all survived (the trim keeps 400)


if __name__ == "__main__":
    unittest.main()
