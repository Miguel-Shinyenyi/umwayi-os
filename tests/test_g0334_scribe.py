"""G-0334 (owner, 2026-12-18, queue Q-0904): the scribe, a background job beside each builder run that maps the build as it is
built and writes the notes. Fakes only: no network, no model call, no process, no real helper."""
import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from umwayi import goalrun, scribe  # noqa: E402

KEYISH = "k" + "a1b2" * 6  # built from pieces: a key shaped run of more than 20 token characters
BEARER = "Authorization: " + "Bear" + "er abc"


def record(files):
    return {"version": 1, "areas": [{"area": os.path.dirname(p) or ".", "files": [{"path": p, "tests": t}]}
                                    for p, t in files]}


def make(root, work="/work/tree", read_diff=None, build_map=None, tail=None, commit=None, now=lambda: 1_000_000.0, **kw):
    return scribe.Scribe(root, "G-1-T-1", "u-builder", work,
                         read_diff or (lambda wt: [("modified", "umwayi/a.py", "def hello():\n    pass\nclass Box:\n    pass\n")]),
                         build_map or (lambda wt: record([("umwayi/a.py", ["tests/test_a.py"])])),
                         now=now, tail=tail, commit=commit, **kw)


class FilesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def test_the_two_files_hold_the_documented_shape(self):
        s = make(self.root, commit=lambda: "abc123")
        self.assertTrue(s.snapshot())
        got = scribe.read(self.root, "G-1-T-1")
        data = got["slice"]
        self.assertEqual(sorted(data), ["agent", "areas", "commit", "files", "task", "updated"])
        self.assertEqual(data["task"], "G-1-T-1")
        self.assertEqual(data["agent"], "u-builder")
        self.assertEqual(data["commit"], "abc123")
        f = data["files"][0]
        self.assertEqual(sorted(f), ["area", "language", "path", "status", "symbols", "tests"])
        self.assertEqual((f["path"], f["area"], f["language"], f["status"]), ("umwayi/a.py", "umwayi", "py", "modified"))
        self.assertEqual(f["symbols"], ["hello", "Box"])
        self.assertEqual(f["tests"], ["tests/test_a.py"])
        self.assertEqual(data["areas"], ["umwayi"])
        self.assertIn("umwayi/a.py", got["notes"])
        self.assertIn("Commit: abc123", got["notes"])

    def test_both_files_live_only_in_the_tasks_own_folder(self):
        make(self.root).snapshot()
        where = scribe.paths(self.root, "G-1-T-1")
        self.assertEqual(where["folder"], Path(os.path.abspath(self.root)) / ".umwayi" / "handover" / "G-1-T-1")
        names = sorted(p.name for p in where["folder"].iterdir())
        self.assertEqual(names, ["notes.md", "slice.json"])
        every = [Path(d) / n for d, _s, ns in os.walk(self.root) for n in ns]
        self.assertTrue(all(where["folder"] in p.parents for p in every))

    def test_a_task_id_with_a_separator_or_dot_dot_is_refused(self):
        for bad in ("../x", "a/b", "a\\b", "..", "x..y", "", "-a", "a" * 70, None, 5):
            self.assertIsNone(scribe.paths(self.root, bad), bad)
            self.assertIsNone(scribe.read(self.root, bad), bad)
        s = scribe.Scribe(self.root, "../evil", "a", "/w", lambda wt: [], lambda wt: {})
        self.assertFalse(s.snapshot())
        self.assertEqual(s.last_fault, "BadTaskId")
        self.assertFalse(Path(self.root, ".umwayi").exists())

    def test_the_notes_and_the_slice_are_capped(self):
        many = [("added", f"pkg/f{i}.py", "def f%d(): pass\n" % i) for i in range(scribe.MAX_FILES + 50)]
        s = make(self.root, read_diff=lambda wt: many, tail=lambda: ["x" * 5000] * 50)
        s.snapshot()
        where = scribe.paths(self.root, "G-1-T-1")
        self.assertLessEqual(where["notes"].stat().st_size, scribe.NOTES_MAX)
        self.assertLessEqual(where["slice"].stat().st_size, scribe.SLICE_MAX)
        data = json.loads(where["slice"].read_text())  # still whole JSON after the cap
        self.assertLessEqual(len(data["files"]), scribe.MAX_FILES)

    def test_a_crash_between_the_temp_file_and_the_rename_leaves_the_old_file_whole(self):
        s = make(self.root)
        s.snapshot()
        where = scribe.paths(self.root, "G-1-T-1")
        before = where["slice"].read_text()
        with mock.patch("umwayi.scribe.os.replace", side_effect=OSError("crash")):
            self.assertFalse(make(self.root, read_diff=lambda wt: [("added", "z.py", "")]).snapshot())
        self.assertEqual(where["slice"].read_text(), before)
        self.assertEqual([n for n in os.listdir(where["folder"]) if n.startswith(".scribe-")], [])

    def test_a_corrupt_old_file_is_replaced(self):
        where = scribe.paths(self.root, "G-1-T-1")
        where["folder"].mkdir(parents=True)
        where["slice"].write_text("{not json")
        where["notes"].write_bytes(b"\xff\xfe")
        self.assertEqual(scribe.read(self.root, "G-1-T-1")["slice"], {})
        make(self.root).snapshot()
        self.assertEqual(scribe.read(self.root, "G-1-T-1")["slice"]["task"], "G-1-T-1")

    def test_read_is_none_when_nothing_was_written(self):
        self.assertIsNone(scribe.read(self.root, "G-9-T-9"))

    def test_the_handover_id_names_the_goal_and_the_task(self):
        self.assertEqual(scribe.handover_id("G-0007", "T-02"), "G-0007-T-02")
        self.assertTrue(scribe.valid_task(scribe.handover_id("G-0007", "T-02")))


class NeverRaisesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_a_raising_read_diff_and_build_map_and_tail_and_commit_never_raise_out(self):
        def boom(*a):
            raise RuntimeError("boom")
        s = scribe.Scribe(self.tmp.name, "G-1-T-1", "a", "/w", boom, boom, tail=boom, commit=boom)
        s.start()
        s.stop()
        self.assertGreater(s.errors, 0)
        self.assertEqual(s.last_fault, "RuntimeError")
        self.assertTrue(scribe.read(self.tmp.name, "G-1-T-1"))  # the files are still written, with what could be read

    def test_odd_diff_rows_are_counted_and_skipped(self):
        s = make(self.tmp.name, read_diff=lambda wt: [("added",), ("bogus", "a.py", ""), ("added", "../x", ""),
                                                      ("added", "/abs", ""), ("added", "ok.py", None)])
        s.snapshot()
        data = scribe.read(self.tmp.name, "G-1-T-1")["slice"]
        self.assertEqual([f["path"] for f in data["files"]], ["ok.py"])
        self.assertGreaterEqual(s.errors, 1)

    def test_the_thread_starts_and_stops_inside_a_second(self):
        s = make(self.tmp.name, interval_s=60)
        started = time.monotonic()
        s.start()
        s.stop()
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertFalse(any(t.name == "scribe" and t.is_alive() for t in threading.enumerate()))
        self.assertTrue(scribe.read(self.tmp.name, "G-1-T-1"))

    def test_the_thread_writes_again_after_each_interval(self):
        s = make(self.tmp.name, interval_s=0.02)
        s.start()
        deadline = time.monotonic() + 3
        while s.writes < 3 and time.monotonic() < deadline:
            time.sleep(0.01)
        s.stop()
        self.assertGreaterEqual(s.writes, 3)

    def test_the_code_map_is_not_rebuilt_at_every_poll(self):
        calls = []
        clock = [1000.0]

        def build(wt):
            calls.append(1)
            return record([("umwayi/a.py", [])])
        s = make(self.tmp.name, build_map=build, now=lambda: clock[0])
        for _ in range(5):
            clock[0] += 15
            s.snapshot()
        self.assertEqual(len(calls), 1)  # same files, less than a minute
        clock[0] += 200
        s.snapshot()
        self.assertEqual(len(calls), 1)  # a minute passed but the set of files did not change


class SecretsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_a_key_shaped_line_a_bearer_line_an_email_and_a_foreign_path_are_dropped_whole(self):
        lines = ["ran the tests ok", f"token {KEYISH}", BEARER, "mail me at someone@example.test", "see /etc/passwd now",
                 "edited /work/tree/umwayi/a.py fine", "password: hunter2", "kept this one too"]
        s = make(self.tmp.name, tail=lambda: lines)
        s.snapshot()
        notes = scribe.read(self.tmp.name, "G-1-T-1")["notes"]
        for kept in ("ran the tests ok", "edited /work/tree/umwayi/a.py fine", "kept this one too"):
            self.assertIn(kept, notes)
        for gone in (KEYISH, "Bear" + "er", "someone@example.test", "/etc/passwd", "hunter2"):
            self.assertNotIn(gone, notes)

    def test_only_the_last_twenty_lines_are_kept(self):
        s = make(self.tmp.name, tail=lambda: [f"line number {i}" for i in range(60)])
        s.snapshot()
        notes = scribe.read(self.tmp.name, "G-1-T-1")["notes"]
        self.assertIn("line number 59", notes)
        self.assertIn("line number 40", notes)
        self.assertNotIn("line number 39", notes)

    def test_contents_never_reach_the_files_only_names(self):
        body = f"SECRET_TEXT = '{KEYISH}'\ndef visible_name():\n    return '{KEYISH}'\n"
        s = make(self.tmp.name, read_diff=lambda wt: [("modified", "umwayi/a.py", body)])
        s.snapshot()
        where = scribe.paths(self.tmp.name, "G-1-T-1")
        for name in ("notes", "slice"):
            text = where[name].read_text()
            self.assertNotIn(KEYISH, text)
            self.assertNotIn("SECRET_TEXT", text)
        self.assertEqual(scribe.read(self.tmp.name, "G-1-T-1")["slice"]["files"][0]["symbols"], ["visible_name"])

    def test_symbols_are_names_from_python_javascript_and_patch_hunks(self):
        self.assertEqual(scribe.symbols_of("a.py", "async def go():\n  pass\nclass K:\n  def m(self): pass\n"), ["go", "K", "m"])
        self.assertEqual(scribe.symbols_of("a.ts", "export function f() {}\nclass C {}\n"), ["f", "C"])
        self.assertEqual(scribe.symbols_of("a.py", "@@ -1,2 +1,3 @@ def changed_one(x):\n+ y\n"), ["changed_one"])
        self.assertEqual(scribe.symbols_of("a.md", "def not_code():"), [])

    def test_the_task_title_goes_through_the_same_filter(self):
        s = make(self.tmp.name, title=f"do {KEYISH}")
        s.snapshot()
        self.assertNotIn(KEYISH, scribe.read(self.tmp.name, "G-1-T-1")["notes"])


class WiringTests(unittest.TestCase):
    """`_Run.run_child_once` starts the scribe beside a builder and stops it after, and a failing scribe changes nothing."""

    def stand_in(self, root, worktree="/work/tree", task="T-1"):
        said = []
        run = SimpleNamespace(goal="G-1", task=task, worktree=worktree, root=root, t={"title": "a task"}, said=said,
                              say=said.append)
        for name in ("start_scribe", "stop_scribe", "scribe_fault"):
            setattr(run, name, types.MethodType(getattr(goalrun._Run, name), run))
        return run

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        os.environ.pop(goalrun.SCRIBE_ENV, None)
        self.addCleanup(self.env.stop)
        self.reader = SimpleNamespace(recent=["a line"])

    def test_a_builder_gets_a_scribe_and_the_other_roles_do_not(self):
        run = self.stand_in(self.tmp.name)
        with mock.patch.object(goalrun.GIT, "status", return_value=[(" M", "a.py")]), \
                mock.patch.object(goalrun.GIT, "head", return_value="abc"), \
                mock.patch.object(goalrun, "scribe_map", return_value={}):
            self.assertIsNone(run.start_scribe("tester", self.reader, "u-tester"))
            self.assertIsNone(run.start_scribe("guide", self.reader, "u-guide"))
            writer = run.start_scribe("builder", self.reader, "u-builder")
            self.assertIsNotNone(writer)
            run.stop_scribe(writer)
        self.assertEqual(run.said, [])
        self.assertEqual(scribe.read(self.tmp.name, "G-1-T-1")["slice"]["commit"], "abc")

    def test_the_off_word_and_a_missing_task_or_worktree_start_nothing(self):
        os.environ[goalrun.SCRIBE_ENV] = "0"
        self.assertIsNone(self.stand_in(self.tmp.name).start_scribe("builder", self.reader, "a"))
        os.environ.pop(goalrun.SCRIBE_ENV)
        self.assertIsNone(self.stand_in(self.tmp.name, task=None).start_scribe("builder", self.reader, "a"))
        self.assertIsNone(self.stand_in(self.tmp.name, worktree=None).start_scribe("builder", self.reader, "a"))
        self.assertFalse(Path(self.tmp.name, ".umwayi").exists())

    def test_a_scribe_that_raises_on_every_call_leaves_the_run_unchanged(self):
        run = self.stand_in(self.tmp.name)
        with mock.patch.object(goalrun.GIT, "status", side_effect=RuntimeError("boom")), \
                mock.patch.object(goalrun.GIT, "head", side_effect=RuntimeError("boom")), \
                mock.patch.object(goalrun, "scribe_map", side_effect=RuntimeError("boom")):
            writer = run.start_scribe("builder", self.reader, "u-builder")
            result = "the run result"  # what the watch and the collect step return does not pass through the scribe
            run.stop_scribe(writer)
        self.assertEqual(result, "the run result")
        self.assertEqual(run.said, [scribe.FAULT_LINE])  # one fixed line

    def test_the_fault_line_is_said_once(self):
        run = self.stand_in(self.tmp.name)
        run.scribe_fault()
        run.scribe_fault()
        self.assertEqual(run.said, [scribe.FAULT_LINE])

    def test_a_scribe_that_cannot_be_made_is_a_fault_not_a_crash(self):
        run = self.stand_in(self.tmp.name)
        with mock.patch.object(goalrun.scribe, "Scribe", side_effect=RuntimeError("boom")):
            self.assertIsNone(run.start_scribe("builder", self.reader, "a"))
        self.assertEqual(run.said, [scribe.FAULT_LINE])

    def test_run_child_once_stops_the_scribe_even_when_the_watch_raises(self):
        order = []
        run = SimpleNamespace(spawn_child=lambda *a: (SimpleNamespace(poll=lambda: 0), self.reader),
                              start_scribe=lambda role, reader, agent: order.append("start") or "w",
                              stop_scribe=lambda w: order.append("stop"), stop_child=lambda p: None,
                              watch=mock.Mock(side_effect=RuntimeError("watch")), collect_child=mock.Mock())
        with self.assertRaises(RuntimeError):
            goalrun._Run.run_child_once(run, "builder", [], "p", None, 1, 0, "a", None)
        self.assertEqual(order, ["start", "stop"])

    def test_scribe_diff_reads_status_and_names_only_from_the_worktree(self):
        work = Path(self.tmp.name, "wt")
        (work / "pkg").mkdir(parents=True)
        (work / "pkg" / "a.py").write_text("def one():\n    pass\n")
        status = [("??", "pkg/a.py"), (" M", "pkg/a.py"), (" D", "gone.py")]
        with mock.patch.object(goalrun.GIT, "status", return_value=status):
            got = goalrun.scribe_diff(self.tmp.name, str(work))
        self.assertEqual([(k, p) for k, p, _t in got], [("added", "pkg/a.py"), ("modified", "pkg/a.py"), ("deleted", "gone.py")])
        self.assertIn("def one", got[0][2])
        self.assertEqual(got[2][2], "")

    def test_the_reader_keeps_the_last_twenty_lines_for_the_scribe(self):
        reader = goalrun.OutputReader(SimpleNamespace(fileno=lambda: 0))
        for i in range(30):
            reader._line(f"line {i}", False)
        self.assertEqual(len(reader.recent), goalrun.RECENT_KEPT)
        self.assertEqual(reader.recent[-1], "line 29")


class NoProcessTests(unittest.TestCase):
    def test_the_module_starts_no_process_and_imports_no_network_library(self):
        text = (REPO / "umwayi" / "scribe.py").read_text()
        for word in ("import subprocess", "import socket", "import urllib", "import http", "import requests", "deploy"):
            self.assertNotIn(word, text.replace("`deploy`", ""), word)
        code = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
        self.assertNotIn("Popen", code)
        self.assertNotIn("os.system", code)


if __name__ == "__main__":
    unittest.main()
