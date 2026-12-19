"""G-0330: a helper command that cannot be started is named in the slice log, and `runuser` is always found.

The owner's real slice on Modal (2026-12-18) printed `not signed in` for Claude, Muse and Codex with no reason, no Claude
fallback line, and `opencode credentials imported (exit -1)`. Every command had raised before it ran. The cause read from
the code: each status env sets `PATH=/usr/local/bin:/usr/bin:/bin`, and Python's subprocess finds the program with the
PATH of the `env` it is given, so a bare `runuser` (which lives in /usr/sbin on Debian) was not found.

Everything here runs on temporary folders and fakes. No `modal`, no account, no model call."""
import os
import stat
import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import container

SECRET_TEXT = "planted-message-" + "q" * 12  # an exception message must never reach the log


class PrincipleTests(unittest.TestCase):
    """What Python does with a bare program name and an `env` argument (the cause, kept as a regression test)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        fake = self.dir / "runuser"
        fake.write_text("#!/bin/sh\nexit 0\n")
        fake.chmod(0o755)

    def test_a_bare_name_is_looked_up_on_the_path_of_the_env_given(self):
        with self.assertRaises(FileNotFoundError):
            subprocess.run(["runuser", "-u", "x", "--", "true"], env={"PATH": "/usr/bin:/bin"}, check=False)
        done = subprocess.run(["runuser", "-u", "x", "--", "true"], env={"PATH": f"{self.dir}:/usr/bin:/bin"}, check=False)
        self.assertEqual(done.returncode, 0)

    def test_an_absolute_path_does_not_depend_on_the_env(self):
        done = subprocess.run([str(self.dir / "runuser"), "-u", "x", "--", "true"], env={"PATH": "/usr/bin:/bin"}, check=False)
        self.assertEqual(done.returncode, 0)


class RunuserPathTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def plant(self, script="#!/bin/sh\nexit 0\n"):
        fake = self.dir / "runuser"
        fake.write_text(script)
        fake.chmod(0o755)
        return fake

    def seen_by(self, runner_name, argv, planted):
        seen = {}

        def fake_run(a, **kw):
            seen["argv"] = a
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")

        folders = (str(self.dir),) if planted else (str(self.dir / "nothing-here"),)
        with mock.patch.object(container, "RUNUSER_DIRS", folders), mock.patch.object(container.subprocess, "run", fake_run):
            getattr(container, runner_name)(argv, env={"PATH": "/usr/bin:/bin"})
        return seen["argv"]

    def test_as_user_keeps_the_plain_name_so_every_pin_on_its_shape_holds(self):
        project = types.SimpleNamespace(user="umwayi-toy")
        self.assertEqual(container.as_user(project, ["x"]), ["runuser", "-u", "umwayi-toy", "--", "x"])

    def test_the_runner_puts_the_found_path_in_front(self):
        fake = self.plant()
        argv = ["runuser", "-u", "umwayi-toy", "--", "x"]
        self.assertEqual(self.seen_by("_run", argv, True), [str(fake), "-u", "umwayi-toy", "--", "x"])

    def test_the_capture_runner_does_the_same(self):
        fake = self.plant()
        argv = ["runuser", "-u", "umwayi-toy", "--", "x"]
        self.assertEqual(self.seen_by("_capture", argv, True), [str(fake), "-u", "umwayi-toy", "--", "x"])

    def test_without_a_found_path_the_plain_name_stays(self):
        argv = ["runuser", "-u", "umwayi-toy", "--", "x"]
        self.assertEqual(self.seen_by("_run", argv, False), argv)

    def test_a_file_that_is_not_executable_is_not_taken(self):
        (self.dir / "runuser").write_text("x")
        (self.dir / "runuser").chmod(0o644)
        with mock.patch.object(container, "RUNUSER_DIRS", (str(self.dir),)):
            self.assertEqual(container.runuser_path(), "runuser")

    def test_another_program_is_never_rewritten(self):
        self.plant()
        argv = ["useradd", "-m", "toy"]
        self.assertEqual(self.seen_by("_run", argv, True), argv)

    def test_the_lookup_covers_the_sbin_folders(self):
        self.assertIn("/usr/sbin", container.RUNUSER_DIRS)
        self.assertIn("/sbin", container.RUNUSER_DIRS)

    def test_the_first_folder_that_holds_it_wins(self):
        other = self.dir / "second"
        other.mkdir()
        (other / "runuser").write_text("#!/bin/sh\n")
        (other / "runuser").chmod(0o755)
        fake = self.plant()
        with mock.patch.object(container, "RUNUSER_DIRS", (str(self.dir), str(other))):
            self.assertEqual(container.runuser_path(), str(fake))

    def test_runuser_argv_builds_the_probe_shape_with_the_found_path(self):
        fake = self.plant()
        with mock.patch.object(container, "RUNUSER_DIRS", (str(self.dir),)):
            self.assertEqual(container.runuser_argv("umwayi-probe", ["x", "--help"]),
                             [str(fake), "-u", "umwayi-probe", "--", "x", "--help"])

    def test_a_real_fake_runuser_in_a_folder_is_found_and_run_with_a_narrow_env(self):
        self.plant("#!/bin/sh\nshift 3\nexec \"$@\"\n")
        with mock.patch.object(container, "RUNUSER_DIRS", (str(self.dir),)):
            code = container._run(["runuser", "-u", "u", "--", "/bin/sh", "-c", "exit 0"], env={"PATH": "/usr/bin:/bin"})
        self.assertEqual(code, 0)


class ProbeCodeUsesTheFoundPathTests(unittest.TestCase):
    """The probe code starts programs with `subprocess.run` itself; its argv must carry the found path (G-0330)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fake = Path(self.tmp.name) / "runuser"
        self.fake.write_text("#!/bin/sh\n")
        self.fake.chmod(0o755)

    def test_route_help_runs_each_help_through_the_found_runuser(self):
        calls, lines = [], []

        def fake_run(argv, **kw):
            calls.append(argv)
            return types.SimpleNamespace(returncode=0, stdout=b"  --model <id>   m\n", stderr=b"")

        with mock.patch.object(container, "RUNUSER_DIRS", (self.tmp.name,)), \
             mock.patch.object(container.shutil, "which", side_effect=lambda c, *a, **k: "/usr/bin/" + c):
            container.route_help(run=fake_run, ensure=lambda run: True, out=lines.append)
        self.assertTrue(calls)
        for argv in calls:
            self.assertEqual(argv[:4], [str(self.fake), "-u", container.PROBE_USER, "--"])

    def test_route_help_names_the_fault_when_the_help_cannot_start(self):
        lines = []
        with mock.patch.object(container.shutil, "which", side_effect=lambda c, *a, **k: "/usr/bin/" + c):
            container.route_help(run=raising(FileNotFoundError(2, SECRET_TEXT)), ensure=lambda run: True, out=lines.append)
        answered = [ln for ln in lines if "did not answer" in ln]
        self.assertEqual(len(answered), len(container.PROBE_ROUTES))
        for ln in answered:
            self.assertTrue(ln.endswith("the help did not answer: could not run: FileNotFoundError errno 2"), ln)
        self.assertFalse(any(SECRET_TEXT in ln for ln in lines))

    def test_route_help_names_a_timeout_too(self):
        lines = []
        with mock.patch.object(container.shutil, "which", side_effect=lambda c, *a, **k: "/usr/bin/" + c):
            container.route_help(run=raising(subprocess.TimeoutExpired("x", 30)), ensure=lambda run: True, out=lines.append)
        self.assertTrue(all(ln.endswith("could not run: TimeoutExpired") for ln in lines if "did not answer" in ln))

    def test_the_proof_probe_asks_for_the_found_runuser(self):
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            return 0

        with mock.patch.object(container, "RUNUSER_DIRS", (self.tmp.name,)):
            try:
                container.probe(self.tmp.name, run=run)
            except Exception:  # the later parts of the proof need a real kernel; only the first two calls matter here
                pass
        self.assertIn([str(self.fake), "-u", "umwayi-probe", "--", "true"], calls)

    def test_no_runuser_argv_is_written_by_hand_in_the_probe_code(self):
        text = (Path(__file__).resolve().parents[1] / "deploy" / "container.py").read_text(encoding="utf-8")
        hand = [ln for ln in text.splitlines() if '["runuser", "-u"' in ln]
        self.assertEqual(len(hand), 1, hand)  # as_user only: tests pin its plain name and the runners put the path in front


class FaultWordsTests(unittest.TestCase):
    def test_a_class_name_and_for_an_os_error_its_errno(self):
        self.assertEqual(container.fault_words(FileNotFoundError(2, SECRET_TEXT)), "FileNotFoundError errno 2")
        self.assertEqual(container.fault_words(PermissionError(13, SECRET_TEXT)), "PermissionError errno 13")
        self.assertEqual(container.fault_words(subprocess.TimeoutExpired("x", 5)), "TimeoutExpired")
        self.assertEqual(container.fault_words(ValueError(SECRET_TEXT)), "ValueError")

    def test_an_os_error_without_an_errno_prints_the_class_alone(self):
        self.assertEqual(container.fault_words(OSError(SECRET_TEXT)), "OSError")

    def test_the_message_text_never_appears(self):
        for exc in (FileNotFoundError(2, SECRET_TEXT), subprocess.SubprocessError(SECRET_TEXT), ValueError(SECRET_TEXT)):
            self.assertNotIn(SECRET_TEXT, container.fault_words(exc))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home = self.base / "home"
        self.home.mkdir()
        self.bin = self.base / "bin"
        self.bin.mkdir()
        self.p = types.SimpleNamespace(id="toy", home=str(self.home), user="umwayi-toy")

    def which(self, name):
        found = self.bin / name
        return str(found) if found.exists() else None

    def present(self, *names):
        for name in names:
            path = self.bin / name
            path.write_text("#!/bin/sh\nexit 0\n")
            path.chmod(0o755)


def raising(exc):
    def run(argv, **kw):
        raise exc
    return run


class SignedInFaultTests(Base):
    def test_a_command_that_cannot_start_names_its_fault_in_the_notes(self):
        self.present("muse")
        notes = {}
        state = container._signed_in("muse", {}, self.p, self.which, raising(FileNotFoundError(2, SECRET_TEXT)), notes)
        self.assertIs(state, False)
        self.assertEqual(notes["muse_fault"], "FileNotFoundError errno 2")

    def test_the_report_line_says_could_not_run_and_never_the_message(self):
        self.present("muse")
        report = container.signin_report(self.p, {}, self.which, raising(FileNotFoundError(2, SECRET_TEXT)),
                                         raising(FileNotFoundError(2, SECRET_TEXT)))
        line = next(ln for ln in report["lines"] if "helper muse" in ln and "variables" not in ln)
        self.assertIn("not signed in", line)
        self.assertIn("could not run: FileNotFoundError errno 2", line)
        self.assertNotIn(SECRET_TEXT, line)

    def test_a_timeout_is_named_too(self):
        self.present("codex")
        run = raising(subprocess.TimeoutExpired("codex", 20))
        report = container.signin_report(self.p, {}, self.which, run, run)
        line = next(ln for ln in report["lines"] if "helper codex" in ln and "variables" not in ln)
        self.assertIn("could not run: TimeoutExpired", line)

    def test_status_head_alone_also_names_the_fault(self):
        self.present("muse")
        head = container.status_head("muse", {}, self.p, self.which, raising(PermissionError(13, SECRET_TEXT)))
        self.assertEqual(head, "could not run: PermissionError errno 13")

    def test_a_command_that_ran_and_failed_still_prints_its_exit_code(self):
        self.present("muse")
        report = container.signin_report(self.p, {}, self.which, lambda argv, **kw: 3,
                                         lambda argv, **kw: (3, "Please sign in again"))
        line = next(ln for ln in report["lines"] if "helper muse" in ln and "variables" not in ln)
        self.assertIn('exit 3, status_head: "Please sign in again"', line)
        self.assertNotIn("could not run", line)

    def test_the_claude_fallback_still_runs_when_status_fails_with_the_token_set(self):
        self.present("claude")
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            return 1 if "status" in argv else 0

        fallback = {}
        self.p.owner = "a" * 16  # G-0310: the token goes to the admin's project only
        report = container.signin_report(self.p, {"CLAUDE_CODE_OAUTH_TOKEN": "tok", container.ADMIN_OWNER_ENV: "a" * 16},
                                         self.which, run, None, fallback=fallback)
        text = "\n".join(report["lines"])
        self.assertIn("claude fallback call ran (exit 0)", text)
        self.assertEqual(len(calls), 2)

    def test_a_fault_on_the_fallback_call_is_named_and_not_signed_in(self):
        self.present("claude")

        def run(argv, **kw):
            if "status" in argv:
                return 1
            raise subprocess.TimeoutExpired("claude", 90)

        self.p.owner = "a" * 16  # G-0310: the token goes to the admin's project only
        report = container.signin_report(self.p, {"CLAUDE_CODE_OAUTH_TOKEN": "tok", container.ADMIN_OWNER_ENV: "a" * 16},
                                         self.which, run, None)
        line = next(ln for ln in report["lines"] if "helper claude" in ln and "not signed in" in ln)
        self.assertIn("could not run: TimeoutExpired", line)


class ImportFaultTests(Base):
    def put_export(self):
        path = self.home / container.OPENCODE_EXPORT
        path.parent.mkdir(parents=True)
        path.write_text("{}")
        return path

    def test_an_import_that_cannot_start_prints_the_exit_and_the_fault_and_removes_the_copy(self):
        path = self.put_export()
        self.present("opencode")
        lines = []
        code = container.import_opencode(self.p, raising(FileNotFoundError(2, SECRET_TEXT)), None, lines.append, self.which)
        self.assertEqual(code, -1)
        self.assertFalse(path.exists())
        self.assertIn("opencode credentials imported (exit -1)", lines[0])
        self.assertTrue(any("could not run: FileNotFoundError errno 2" in ln for ln in lines))
        self.assertFalse(any(SECRET_TEXT in ln for ln in lines))

    def test_the_capture_path_names_the_fault_too(self):
        self.put_export()
        self.present("opencode")
        lines = []
        code = container.import_opencode(self.p, None, raising(subprocess.TimeoutExpired("opencode", 60)), lines.append, self.which)
        self.assertEqual(code, -1)
        self.assertTrue(any("could not run: TimeoutExpired" in ln for ln in lines))

    def test_a_clean_import_prints_one_line_only(self):
        self.put_export()
        self.present("opencode")
        lines = []
        code = container.import_opencode(self.p, lambda argv, **kw: 0, None, lines.append, self.which)
        self.assertEqual(code, 0)
        self.assertEqual(len(lines), 1)


if __name__ == "__main__":
    unittest.main()
