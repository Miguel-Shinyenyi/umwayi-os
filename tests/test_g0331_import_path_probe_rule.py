"""G-0331: what the owner's probe on Modal showed after PR 507 (2026-12-18), and the guide's points on PR 507. The OpenCode import
still ended with exit -1 and no reason, because its argv was built with the plain `runuser` and went to the probe's own runner;
Copilot answered `ready` and exited 0 but its footer lines made the last line the wrong one. These tests use fakes only (no
program, no network). The Modal run is the only proof of each fix."""
from __future__ import annotations

import contextlib
import io
import os
import pathlib
import re
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import container
from umwayi import routeprobe

REPO = pathlib.Path(__file__).resolve().parents[1]


class Done:
    def __init__(self, code, out=b""):
        self.returncode, self.stdout = code, out


def project(home):
    return SimpleNamespace(id="probe", home=home, user=container.PROBE_USER)


class ImportPathTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        path = os.path.join(self.home, container.OPENCODE_EXPORT)
        os.makedirs(os.path.dirname(path))
        with open(path, "w") as f:
            f.write("{}")
        self.lines = []

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_import_argv_starts_with_the_found_runuser_not_the_plain_name(self):
        seen = []

        def run(argv, **kw):
            seen.append(list(argv))
            return 0

        with mock.patch.object(container, "runuser_path", return_value="/found/runuser"):
            code = container.import_opencode(project(self.home), run, None, self.lines.append, which=lambda c: "/bin/" + c)
        self.assertEqual(code, 0)
        self.assertEqual(seen[0][:4], ["/found/runuser", "-u", container.PROBE_USER, "--"])
        self.assertEqual(seen[0][5:8], ["auth", "import", "--standalone"])

    def test_a_runner_that_raises_prints_the_fault_words_and_nothing_else(self):
        def run(argv, **kw):
            raise FileNotFoundError(2, "No such file", "/secret/path/runuser")

        code = container.import_opencode(project(self.home), run, None, self.lines.append, which=lambda c: "/bin/" + c)
        self.assertEqual(code, -1)
        text = "\n".join(self.lines)
        self.assertIn("opencode credentials imported (exit -1)", text)
        self.assertIn("opencode import could not run: FileNotFoundError errno 2", text)
        self.assertNotIn("/secret/path", text)

    def test_a_negative_exit_code_without_an_exception_is_named_as_a_signal(self):
        code = container.import_opencode(project(self.home), lambda argv, **kw: -1, None, self.lines.append, which=lambda c: "/bin/" + c)
        self.assertEqual(code, -1)
        self.assertIn("opencode import was stopped by signal 1", "\n".join(self.lines))

    def test_the_copy_of_the_export_is_deleted_whatever_happens(self):
        container.import_opencode(project(self.home), lambda argv, **kw: 3, None, self.lines.append, which=lambda c: "/bin/" + c)
        self.assertFalse(os.path.exists(os.path.join(self.home, container.OPENCODE_EXPORT)))

    def test_the_platform_probe_shows_why_the_import_could_not_run(self):
        def run(argv, **kw):
            if "import" in argv:
                raise FileNotFoundError(2, "x")
            return Done(0, b"ready\n")

        with tempfile.TemporaryDirectory() as cwd:
            container.probe_platforms(self.home, cwd, {"present": ["muse", "opencode"]}, run, self.lines.append,
                                      {"PATH": "/usr/bin", "LANG": "C.UTF-8"}, which=lambda c: "/usr/bin/" + c)
        self.assertIn("probe_platforms: project probe: opencode import could not run: FileNotFoundError errno 2", self.lines)

    def test_a_signal_stop_of_the_import_also_reaches_the_platform_probe_line(self):
        def run(argv, **kw):
            return Done(-1 if "import" in argv else 0, b"ready\n")

        with tempfile.TemporaryDirectory() as cwd:
            container.probe_platforms(self.home, cwd, {"present": ["opencode"]}, run, self.lines.append,
                                      {"PATH": "/usr/bin", "LANG": "C.UTF-8"}, which=lambda c: "/usr/bin/" + c)
        self.assertIn("probe_platforms: project probe: opencode import was stopped by signal 1", self.lines)


class RunuserNoteTests(unittest.TestCase):
    def test_the_fallback_prints_one_fixed_line_once_per_process(self):
        buf = io.StringIO()
        with mock.patch.object(container, "RUNUSER_DIRS", ()), mock.patch.object(container, "_RUNUSER_NOTE", []), \
                contextlib.redirect_stderr(buf):
            first = container.runuser_path()
            second = container.runuser_path()
        self.assertEqual((first, second), ("runuser", "runuser"))
        self.assertEqual(buf.getvalue().splitlines(), ["runuser not found in known folders"])

    def test_a_found_runuser_prints_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "runuser")
            open(exe, "w").close()
            os.chmod(exe, 0o755)
            buf = io.StringIO()
            with mock.patch.object(container, "RUNUSER_DIRS", (tmp,)), mock.patch.object(container, "_RUNUSER_NOTE", []), \
                    contextlib.redirect_stderr(buf):
                self.assertEqual(container.runuser_path(), exe)
        self.assertEqual(buf.getvalue(), "")


class RouteHelpFirstLineTests(unittest.TestCase):
    def first_line(self, found):
        lines = []
        with mock.patch.object(container, "runuser_path", return_value=found):
            container.route_help(run=lambda argv, **kw: Done(0, b""), ensure=lambda run: False, out=lines.append)
        return lines

    def test_the_first_line_names_the_runuser_that_was_found(self):
        self.assertEqual(self.first_line("/usr/sbin/runuser")[0], "route_help: runuser at /usr/sbin/runuser")

    def test_it_says_not_found_for_the_plain_name(self):
        self.assertEqual(self.first_line("runuser")[0], "route_help: runuser at not found")


class AnsweredRuleTests(unittest.TestCase):
    def test_a_keyring_notice_then_ready_is_answered(self):
        self.assertTrue(routeprobe.answered(0, False, "Reading API keys from the system keyring (set them)\nready\n"))

    def test_the_copilot_footer_after_the_answer_does_not_matter(self):
        self.assertTrue(routeprobe.answered(0, False, "ready\nChanges +0 -0\nAI Credits 0.11 (2s)\n"))

    def test_not_ready_and_already_are_not_the_answer(self):
        self.assertFalse(routeprobe.answered(0, False, "not ready\n"))
        self.assertFalse(routeprobe.answered(0, False, "already\n"))
        self.assertFalse(routeprobe.answered(0, False, "Error: connection already open\n"))
        self.assertFalse(routeprobe.answered(0, False, "the service is not ready\n"))

    def test_ready_with_exit_one_or_a_time_out_is_not(self):
        self.assertFalse(routeprobe.answered(1, False, "ready\n"))
        self.assertFalse(routeprobe.answered(0, True, "ready\n"))

    def test_a_short_line_that_ends_with_the_word_counts_and_a_long_one_does_not(self):
        self.assertFalse(routeprobe.answered(0, False, "The CLI is ready\n"))  # G-0328 point 2: only the line ready alone is the answer
        self.assertFalse(routeprobe.answered(0, False, "model says ready\n"))
        self.assertFalse(routeprobe.answered(0, False, "x" * 60 + " ready\n"))

    def test_case_and_end_punctuation_do_not_matter_and_nothing_is_not_an_answer(self):
        self.assertTrue(routeprobe.answered(0, False, "READY!\n"))
        self.assertFalse(routeprobe.answered(0, False, ""))
        self.assertFalse(routeprobe.answered(0, False, None))

    def test_the_platform_probe_uses_the_same_rule_and_names_the_model(self):
        lines = []
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as cwd:
            path = os.path.join(home, container.OPENCODE_EXPORT)
            os.makedirs(os.path.dirname(path))
            with open(path, "w") as f:
                f.write("{}")

            def run(argv, **kw):
                tool = os.path.basename(argv[argv.index("--") + 1]) if "--" in argv else argv[0]
                out = {"claude": b"ready\nChanges +0 -0\n", "muse": b"not ready\n", "opencode": b"ready\n"}.get(tool, b"ready\n")
                return Done(0, out)

            res = container.probe_platforms(home, cwd, {"present": ["muse", "opencode"]}, run, lines.append,
                                            {"PATH": "/usr/bin", "LANG": "C.UTF-8", "CLAUDE_CODE_OAUTH_TOKEN": "t" * 10},
                                            which=lambda c: "/usr/bin/" + c)
        self.assertEqual(res, {"claude": {"ok": True}, "muse": {"ok": False}, "opencode": {"ok": True}})
        self.assertIn("probe_platforms: claude: ok, model default", lines)
        self.assertIn("probe_platforms: opencode: ok, model " + container.OPENCODE_PROBE_MODEL, lines)
        self.assertIn("probe_platforms: muse: failed", lines)


class TestFilesImportOsTests(unittest.TestCase):
    def test_each_test_file_that_uses_os_path_imports_os(self):
        for name in ("test_g0315_probe_routes", "test_g0324_probe_setup", "test_g0327_probe_points",
                     "test_g0328_probe_platforms", "test_g0330_slice_reasons", "test_g0331_import_path_probe_rule"):
            text = (REPO / "tests" / f"{name}.py").read_text(encoding="utf-8")
            if re.search(r"\bos\.", text):
                self.assertRegex(text, re.compile(r"^import os$", re.M), name)


if __name__ == "__main__":
    unittest.main()
