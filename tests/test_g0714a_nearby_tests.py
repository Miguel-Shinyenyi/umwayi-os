"""G-0714a (owner order 2026-12-27): a build and a fix try are test aware. Scratch git repos, real `python -m unittest` runs.

PR 578: four builders changed log lines and six tests that pinned the old text failed in CI. These tests fail on a git archive of origin/main
(no `text_pins`, no `nearby_tests`) and pass with the change."""
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from umwayi import goalloop, goallog, goalpacket, goalpush, goalrun, nearby, pinning

OLD = "widget started the long run now"
NEW = "widget began the long run today"
GOAL, TASK = "G-0001", "T-01"


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), "-c", "user.email=a@b.c", "-c", "user.name=t", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def scratch(extra_tests=None):
    """A repo with lib/widget.py, a test that asserts its log line, one unrelated test; the base commit. Returns (tmp, root, base sha)."""
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    (root / "lib").mkdir()
    (root / "tests").mkdir()
    (root / "lib" / "__init__.py").write_text("", encoding="utf-8")
    (root / "tests" / "__init__.py").write_text("", encoding="utf-8")
    (root / "lib" / "widget.py").write_text(f'def line():\n    return "{OLD}"\n', encoding="utf-8")
    (root / "tests" / "test_widget_log.py").write_text(
        "import unittest\nfrom lib import widget\n\n\nclass T(unittest.TestCase):\n    def test_line(self):\n"
        f"        self.assertEqual(widget.line(), \"{OLD}\")\n", encoding="utf-8")
    (root / "tests" / "test_unrelated.py").write_text(
        "import unittest\n\n\nclass U(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n", encoding="utf-8")
    for name, body in (extra_tests or {}).items():
        (root / "tests" / name).write_text(body, encoding="utf-8")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    return tmp, root, git(root, "rev-parse", "HEAD")


def rename_line(root):
    (root / "lib" / "widget.py").write_text(f'def line():\n    return "{NEW}"\n', encoding="utf-8")
    git(root, "commit", "-q", "-am", "rename the log line")


def diff_of(root, base):
    return git(root, "diff", "--unified=0", "--no-ext-diff", "--no-renames", "--no-color", base, "HEAD") + "\n"


class FakeGit:
    def __init__(self, root, base):
        self.root, self.base = root, base

    def fix_diff(self, _root, _path, _base):
        return diff_of(self.root, self.base)


class Stub:
    nearby_tests = goalrun._Run.nearby_tests
    nearby_base = goalrun._Run.nearby_base
    failing_modules = staticmethod(goalrun._Run.failing_modules)  # Q-1935
    ranked_nearby = goalrun._Run.ranked_nearby  # G-0716v
    nearby_sibling_groups = goalrun._Run.nearby_sibling_groups
    known_base_failures = goalrun._Run.known_base_failures
    all_test_modules = staticmethod(goalrun._Run.all_test_modules)
    read_module = staticmethod(goalrun._Run.read_module)

    def __init__(self, root, base, changed):
        self.root, self.worktree, self.base, self.goal, self.task = str(root), str(root), base, GOAL, TASK
        self.own_diff = (base, "x", tuple(changed))
        self.said, self.events, self.why, self.ended = [], [], [], None

    def say(self, line):
        self.said.append(line)

    def record_event(self, kind, data):
        self.events.append((kind, data))

    def keep_why(self, lines):
        self.why += list(lines)

    def finish(self, cause, **kw):
        self.ended = (cause, kw)
        raise goalrun._Done(goalrun.Outcome(2, "failed", "tests", cause))


def run_step(root, base, plan, changed=("lib/widget.py",)):
    stub = Stub(root, base, changed)
    goalrun._NEARBY_BASE.clear()
    with mock.patch.object(goalrun, "GIT", FakeGit(root, base)), mock.patch.object(goalpush, "nearby_plan", return_value=plan), \
            mock.patch.object(goalrun, "_project_command", return_value=goalrun.anyproject.DEFAULT_TEST_COMMAND):
        try:
            stub.nearby_tests()
        except goalrun._Done:
            pass
    return stub


FULL = {"full": True, "python": {"run": True, "files": None}}


class TextPins(unittest.TestCase):
    def test_a_renamed_log_line_finds_the_test_that_pins_it(self):
        tmp, root, base = scratch()
        self.addCleanup(tmp.cleanup)
        rename_line(root)
        got = pinning.text_pins(root, diff_of(root, base))
        self.assertEqual([(e["test"], e["kind"], e["file"]) for e in got], [("tests/test_widget_log.py", "text", "lib/widget.py")])
        self.assertEqual(got[0]["line"], 7)
        self.assertIn("widget started", got[0]["text"])

    def test_short_strings_placeholders_only_and_unchanged_text_are_not_pins(self):
        diff = ("diff --git a/lib/a.py b/lib/a.py\n--- a/lib/a.py\n+++ b/lib/a.py\n@@ -1,3 +1,3 @@\n"
                '-x = "short"\n-y = f"{one} {two}"\n-z = "this stays the same text"\n-w = f"count {n} of the old line"\n'
                '+z = "this stays the same text"\n+w = f"count {n} of the new line"\n')
        got = pinning.removed_texts(diff)
        self.assertEqual([t for _p, t in got], ["of the old line"])  # `count` is under 12 characters; hole pieces are cut

    def test_a_test_file_in_the_diff_is_not_scanned_for_removed_text(self):
        diff = "diff --git a/tests/test_a.py b/tests/test_a.py\n--- a/tests/test_a.py\n+++ b/tests/test_a.py\n@@ -1 +1 @@\n-x = \"an old long line here\"\n"
        self.assertEqual(pinning.removed_texts(diff), [])

    def test_the_builder_prompt_names_them_next_to_the_pin_block(self):
        file_pin = {"test": "tests/test_widget_log.py", "kind": "imports", "line": 2, "text": "from lib import widget", "count": 1, "file": "lib/widget.py"}
        text_pin = {"test": "tests/test_widget_log.py", "kind": "text", "line": 7, "text": OLD, "count": 1, "file": "lib/widget.py"}
        both = pinning.builder_section([file_pin, text_pin])
        self.assertIn("Tests that pin these files", both)
        self.assertIn("These tests assert the old text of what you change: update them with your change", both)
        self.assertIn(OLD, both)
        self.assertIn("Pins read:", both)
        only = pinning.builder_section([text_pin])
        self.assertIn("old text of what you change", only)
        self.assertNotIn("Pins read:", only)  # the missing `Pins read:` line stays a note for file pins
        self.assertNotIn("old text", pinning.builder_section([file_pin]))


class Selection(unittest.TestCase):
    def mods(self, n):
        return [f"tests/test_m{i:02d}.py" for i in range(n)]

    def test_cap_of_twelve_and_text_first(self):
        plan = {"full": False, "python": {"run": True, "files": self.mods(30)}}
        got, full = nearby.select(plan, text_tests=["tests/test_text.py"], pin_tests=["tests/test_pin.py"], cap=12)
        self.assertFalse(full)
        self.assertEqual(len(got), 12)
        self.assertEqual(got[:2], ["tests.test_text", "tests.test_pin"])

    def test_full_suite_plan_falls_back_to_pin_tests_only(self):
        got, full = nearby.select(FULL, text_tests=["tests/test_text.py"], pin_tests=["tests/test_pin.py", "tests/test_text.py"])
        self.assertTrue(full)
        self.assertEqual(got, ["tests.test_text", "tests.test_pin"])
        self.assertEqual(nearby.select(None, [], ["tests/test_pin.py"])[0], ["tests.test_pin"])  # no plan reads as FULL SUITE
        self.assertTrue(nearby.full_suite({"full": False, "python": {"run": True, "files": None}}))
        self.assertFalse(nearby.full_suite({"full": False, "python": {"run": False, "files": []}}))

    def test_only_branch_failures_count(self):
        self.assertEqual(nearby.only_branch(["tests.a.T.t1", "tests.a.T.t2"], ["tests.a.T.t1"]), ["tests.a.T.t2"])
        self.assertEqual(nearby.only_branch(["tests.a.T.t1"], None), ["tests.a.T.t1"])
        self.assertEqual(nearby.tail(0, 0), "")
        self.assertEqual(nearby.tail(3, 1), "Nearby tests: 3 runs, 1 failed tries from them.")


class TheStep(unittest.TestCase):
    def test_a_renamed_log_line_that_a_test_pins_fails_the_try_with_the_test_name(self):
        tmp, root, base = scratch()
        self.addCleanup(tmp.cleanup)
        rename_line(root)
        stub = run_step(root, base, FULL)
        self.assertEqual(stub.ended[0], "nearby_tests")
        self.assertIn("tests.test_widget_log.T.test_line", stub.ended[1]["error"])
        self.assertTrue(goallog.failure_line(stub.ended[1]["error"]))
        self.assertEqual(stub.events, [(goallog.NEARBY_RUN_KIND, {"failed": 1})])
        self.assertTrue(any("nearby tests failed" in s for s in stub.said))
        self.assertTrue(any("FULL SUITE" in s for s in stub.said))
        self.assertEqual(goalpacket.reason_for("nearby_tests"), ("failed", "tests"))

    def test_a_change_that_keeps_the_text_passes(self):
        tmp, root, base = scratch()
        self.addCleanup(tmp.cleanup)
        (root / "lib" / "widget.py").write_text(f'def line():\n    return "{OLD}"\n\n\ndef more():\n    return 1\n', encoding="utf-8")
        git(root, "commit", "-q", "-am", "add a function")
        stub = run_step(root, base, FULL)
        self.assertIsNone(stub.ended)
        self.assertEqual(stub.events, [(goallog.NEARBY_RUN_KIND, {"failed": 0})])

    def test_a_nearby_test_that_already_fails_on_base_does_not_fail_the_try(self):
        broken = "import unittest\nfrom lib import widget\n\n\nclass B(unittest.TestCase):\n    def test_broken(self):\n        self.assertEqual(1, 2)\n"
        tmp, root, base = scratch({"test_broken_on_main.py": broken})
        self.addCleanup(tmp.cleanup)
        (root / "lib" / "widget.py").write_text(f'def line():\n    return "{OLD}"\n\n\ndef more():\n    return 1\n', encoding="utf-8")
        git(root, "commit", "-q", "-am", "add a function")
        stub = run_step(root, base, FULL)
        self.assertIsNone(stub.ended)  # test_broken fails on the branch and on the base
        self.assertTrue(any("also fail on the base" in s for s in stub.said))
        self.assertEqual(stub.events, [(goallog.NEARBY_RUN_KIND, {"failed": 0})])

    def test_a_failing_test_file_the_builder_added_fails_the_try(self):
        """The audit of PR 580: a module that is not on the base fails there for want of the file, so it must not be dropped as a base failure."""
        tmp, root, base = scratch()
        self.addCleanup(tmp.cleanup)
        added = "import unittest\nfrom lib import widget\n\n\nclass N(unittest.TestCase):\n    def test_new_and_failing(self):\n        self.assertEqual(1, 2)\n"
        (root / "tests" / "test_added_by_builder.py").write_text(added, encoding="utf-8")
        (root / "lib" / "widget.py").write_text(f'def line():\n    return "{OLD}"\n\n\ndef more():\n    return 1\n', encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "add a test")
        stub = run_step(root, base, FULL)
        self.assertIsNotNone(stub.ended)
        self.assertEqual(stub.ended[0], "nearby_tests")  # the cause word, not a tautology (guide G-0408 point 1)
        self.assertIn("test_added_by_builder.N.test_new_and_failing", stub.ended[1]["error"])
        self.assertTrue(goallog.failure_line(stub.ended[1]["error"]))

    def test_a_module_with_no_test_in_it_fails_nothing(self):
        """Python 3.12 and later exit 5 and print NO TESTS RAN for a module that holds no test; a builder's helper file under tests/ is not a failure."""
        tmp, root, base = scratch()
        self.addCleanup(tmp.cleanup)
        (root / "tests" / "test_helper_only.py").write_text("y = 2\n", encoding="utf-8")
        (root / "lib" / "widget.py").write_text(f'def line():\n    return "{OLD}"\n\n\ndef more():\n    return 1\n', encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "a helper file")
        stub = run_step(root, base, FULL)
        self.assertIsNone(stub.ended)
        self.assertEqual(stub.events, [(goallog.NEARBY_RUN_KIND, {"failed": 0})])

    def test_the_base_is_run_once_per_task(self):
        broken = "import unittest\nfrom lib import widget\n\n\nclass B(unittest.TestCase):\n    def test_broken(self):\n        self.assertEqual(1, 2)\n"
        tmp, root, base = scratch({"test_broken_on_main.py": broken})
        self.addCleanup(tmp.cleanup)
        (root / "lib" / "widget.py").write_text(f'def line():\n    return "{OLD}"\n\n\ndef more():\n    return 1\n', encoding="utf-8")
        git(root, "commit", "-q", "-am", "add a function")
        stub = run_step(root, base, FULL)
        self.assertEqual(len(goalrun._NEARBY_BASE), 1)  # the base answer is kept
        archives = []
        real = goalrun._run_tool
        with mock.patch.object(goalrun, "GIT", FakeGit(root, base)), mock.patch.object(goalpush, "nearby_plan", return_value=FULL), \
                mock.patch.object(goalrun, "_run_tool", side_effect=lambda argv, *a, **k: archives.append(argv) or real(argv, *a, **k)):
            again = Stub(root, base, ("lib/widget.py",))
            again.nearby_tests()  # same task, same base, same modules: the branch runs again, the base is not archived again
        self.assertIsNone(again.ended)
        self.assertEqual(archives, [])
        self.assertIsNone(stub.ended)

    def test_a_logbook_fault_or_a_timeout_is_free(self):
        tmp, root, base = scratch()
        self.addCleanup(tmp.cleanup)
        rename_line(root)
        for answer, word in (((1, b"FAIL\nthe logbook holds the logbook lock\n"), "log_fault"), ((None, b""), "timeout")):
            with mock.patch.object(goalrun, "_run_test", return_value=answer):
                stub = run_step(root, base, FULL)
            self.assertIsNone(stub.ended, word)
            self.assertTrue(any(word in s and "no try is lost" in s for s in stub.said), word)

    def test_the_plan_files_run_when_the_plan_is_not_full_and_a_run_with_no_modules_does_nothing(self):
        tmp, root, base = scratch()
        self.addCleanup(tmp.cleanup)
        (root / "lib" / "other.py").write_text("X = 1\n", encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "other")
        plan = {"full": False, "python": {"run": True, "files": ["tests/test_unrelated.py"]}}
        stub = run_step(root, base, plan, changed=("lib/other.py",))
        self.assertIsNone(stub.ended)
        self.assertEqual(stub.events, [(goallog.NEARBY_RUN_KIND, {"failed": 0})])
        self.assertTrue(any("1 module(s)" in s and "FULL SUITE" not in s for s in stub.said))
        quiet = run_step(root, base, {"full": False, "python": {"run": False, "files": []}}, changed=("docs/x.md",))
        self.assertEqual((quiet.events, quiet.said), ([], []))

    def test_off_switch(self):
        self.assertFalse(nearby.enabled({"UMWAYI_NEARBY_TESTS": "0"}))
        self.assertTrue(nearby.enabled({}))
        self.assertEqual(nearby.seconds({"UMWAYI_NEARBY_SECONDS": "5"}), nearby.DEFAULT_SECONDS)
        self.assertEqual(nearby.seconds({"UMWAYI_NEARBY_SECONDS": "120"}), 120.0)


def edit_pin_test(root):
    path = root / "tests" / "test_widget_log.py"
    path.write_text(path.read_text(encoding="utf-8").replace(OLD, NEW), encoding="utf-8")
    git(root, "commit", "-q", "-am", "update the pinning test")


class ScopeOfTheTexts(unittest.TestCase):
    """The coordinator's gap: a gate that fails a try the builder cannot fix would stall tasks."""

    def stub(self, root, base, fix=None):
        stub = Stub(root, base, ("lib/widget.py",))
        stub.packet = types.SimpleNamespace(files=("lib/widget.py",))
        stub.fix = fix
        stub.allowed_tests = types.MethodType(goalrun._Run.allowed_tests, stub)
        stub.scope_files = types.MethodType(goalrun._Run.scope_files, stub)
        return stub

    def files(self, stub):
        with mock.patch.object(goalrun, "GIT", types.SimpleNamespace(
                fix_diff=lambda *a: diff_of(Path(stub.root), stub.base), count_ahead=lambda *a: 1)):
            return stub.scope_files()

    def test_a_builder_that_renames_the_line_and_edits_the_pinning_test_passes_scope_and_the_nearby_run(self):
        tmp, root, base = scratch()
        self.addCleanup(tmp.cleanup)
        rename_line(root)
        edit_pin_test(root)
        stub = self.stub(root, base)
        files = self.files(stub)
        self.assertEqual(files, ("lib/widget.py", "tests/test_widget_log.py"))
        self.assertEqual(goalpacket.scope_violations(["lib/widget.py", "tests/test_widget_log.py"], files), [])
        self.assertIsNone(run_step(root, base, FULL).ended)

    def test_the_same_edit_to_an_unrelated_test_is_still_out_of_scope(self):
        tmp, root, base = scratch()
        self.addCleanup(tmp.cleanup)
        rename_line(root)
        stub = self.stub(root, base)
        files = self.files(stub)  # the pinning test still holds the old text: it may be changed, the other may not
        self.assertEqual(files, ("lib/widget.py", "tests/test_widget_log.py"))
        self.assertEqual(goalpacket.scope_violations(["tests/test_unrelated.py"], files), ["tests/test_unrelated.py"])
        self.assertEqual(goalrun.fix_scope_word("tests/test_unrelated.py", (), files), "test")
        self.assertIsNone(goalrun.fix_scope_word("tests/test_widget_log.py", (), files))

    def test_a_fix_try_after_a_nearby_failure_may_edit_the_failing_test_file(self):
        tmp, root, base = scratch()
        self.addCleanup(tmp.cleanup)
        stub = self.stub(root, base, fix={"publish": True, "names": ["tests.test_widget_log.T.test_line"]})
        with mock.patch.object(goalrun, "GIT", types.SimpleNamespace(count_ahead=lambda *a: 0)):
            files = stub.scope_files()
        self.assertEqual(files, ("lib/widget.py", "tests/test_widget_log.py"))
        self.assertIsNone(goalrun.fix_scope_word("tests/test_widget_log.py", (), files))
        other = self.stub(root, base, fix={"ci": True, "names": ["tests.test_widget_log.T.test_line"]})
        with mock.patch.object(goalrun, "GIT", types.SimpleNamespace(count_ahead=lambda *a: 0)):
            self.assertEqual(other.scope_files(), ("lib/widget.py",))  # a CI failure list does not widen the scope

    def test_the_fix_prompt_names_the_files_as_editable(self):
        pkt = types.SimpleNamespace(goal="Change the widget log line.", context=["lib/widget.py"], checks=["A test passes."],
                                    files=["lib/widget.py"], budget_uu=1)
        text = goalrun.fix_builder_prompt(pkt, {"try_n": 1}, GOAL, TASK, "br", "2026-12-27", "nonce1", editable=["tests/test_widget_log.py"])
        self.assertIn("These test files assert the old text; you may change them: tests/test_widget_log.py.", text)
        self.assertNotIn("you may change them", goalrun.fix_builder_prompt(pkt, {"try_n": 1}, GOAL, TASK, "br", "2026-12-27", "nonce1"))

    def test_the_plan_prompt_asks_for_the_tests_that_hold_changed_text(self):
        self.assertIn("grep tests/ for the old text", goalrun._planning_text("Goal text.", "n1"))


class SliceEnd(unittest.TestCase):
    def test_the_line_names_runs_and_failed_tries_only_when_there_were_runs(self):
        plain = goalloop.slice_end_text(0, 747, 3, 2)
        self.assertNotIn("Nearby tests", plain)
        self.assertNotIn("Nearby tests", goalloop.slice_end_text(0, 747, 3, 2, nearby=(0, 0)))
        self.assertTrue(goalloop.slice_end_text(0, 747, 3, 2, nearby=(4, 1)).endswith("Nearby tests: 4 runs, 1 failed tries from them."))

    def test_the_counts_read_the_task_logs(self):
        from umwayi import goalstate as gs
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch.object(gs, "list_goals", return_value=[GOAL]), mock.patch.object(gs, "list_tasks", return_value=[TASK]):
            path = Path(tmp.name) / "events.log"
            w = goallog.Writer(path, lambda: 1_900_000_000).open()
            w.append(goallog.NEARBY_RUN_KIND, {"failed": 1})
            w.append(goallog.NEARBY_RUN_KIND, {"failed": 0})
            with mock.patch.object(gs, "events_path", return_value=path):
                self.assertEqual(goalloop.nearby_counts(tmp.name, 1_800_000_000), (2, 1))
                self.assertEqual(goalloop.nearby_counts(tmp.name, 1_950_000_000), (0, 0))


if __name__ == "__main__":
    unittest.main()
