"""G-0327: the guide's points on PR 503 (G-0324): one scrub for every printed line of CLI output, a safe `_empty_folder`, the
probe home empty after a failed run, and the `route_help` entrypoint that prints the flag lines of the route CLIs from inside
the image. Nothing here ran on Modal; the owner's next probe is the proof."""
from __future__ import annotations

import os
import pathlib
import re
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import container
from umwayi import routeprobe

REPO = pathlib.Path(__file__).resolve().parents[1]
OWNER = "b763290f3fab2d3d"
# A random looking run and a JWT shaped string, built from pieces so no key shaped literal is in the file.
LONG = "Zq7K" * 9
JWT = ".".join(["eyJ" + "hbGciOiJIUzI1NiIsInR5cCI6", "eyJ" + "zdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6", "SflKx" + "wRJSMeKKF2QT4fwpMeJf36POk6yJV"])


def line(secret):
    # Enough plain words around it: a line that is mostly secret is dropped whole (that rule is its own test elsewhere).
    return f"the request to the service was rejected for {secret} because the sign in has expired, so please sign in again"


def setUpModule():
    """G-0427: kimi and amp are off by default (the free rule); these tests still exercise their probe code."""
    from unittest import mock as _mock
    patch = _mock.patch("deploy.container.cli_on", return_value=True)
    patch.start()
    unittest.addModuleCleanup(patch.stop)


class Done:
    def __init__(self, code, out=b""):
        self.returncode, self.stdout = code, out


class SharedScrubTests(unittest.TestCase):
    def test_the_scrub_turns_a_long_run_and_a_jwt_shaped_string_into_the_placeholder(self):
        for secret in (LONG, JWT):
            head = container.scrub_head(line(secret))
            self.assertIn("<redacted>", head)
            self.assertNotIn(secret, head)
            for part in secret.split("."):
                self.assertNotIn(part, head)

    def test_the_status_head_uses_it(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        project = types.SimpleNamespace(id="toy", user="umwayi-toy", home=tmp.name)
        for secret in (LONG, JWT):
            got = container.status_head("muse", {}, project, which=lambda n: "/usr/bin/" + n,
                                        capture=lambda argv, **kw: (1, line(secret) + "\n"))
            self.assertIn("<redacted>", got)
            self.assertNotIn(secret, got)

    def test_the_probe_failure_line_uses_it(self):
        for secret in (LONG, JWT):
            lines = self.probe({"kimi": line(secret).encode() + b"\n"})
            text = "\n".join(lines)
            self.assertIn('probe_routes: kimi: output line 1: "the request to the service was rejected for <redacted> because the sign in has expired, so please sign in again"', text)
            self.assertNotIn(secret, text)

    def test_the_probe_failure_line_calls_the_one_function(self):
        src = (REPO / "deploy" / "container.py").read_text(encoding="utf-8")
        body = src[src.index("def probe_routes"):src.index("def _empty_folder")]
        self.assertIn("scrub_lines(", body)
        self.assertNotIn("re.sub(", body, "no pattern code of its own in the probe: the one function is shared")

    def probe(self, outputs, home=None, run_override=None, parent=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        mount, work = os.path.join(tmp.name, "logins"), os.path.join(tmp.name, "work")
        os.makedirs(work)
        path = os.path.join(mount, OWNER, ".kimi-code", "x")
        os.makedirs(os.path.dirname(path))
        open(path, "w").write("x")
        entry = mock.Mock(pw_uid=4242, pw_gid=4242)
        entry.pw_dir = home if home is not None else mock.Mock()
        lines = []

        def fake_run(argv, **kw):
            tool = os.path.basename(argv[argv.index("--") + 1])
            return Done(1, outputs.get(tool, b"not signed in\n"))

        with mock.patch("pwd.getpwnam", return_value=entry), mock.patch("os.chown"), \
                mock.patch.object(routeprobe.shutil, "which", side_effect=lambda c: "/usr/bin/" + c):
            container.probe_routes(OWNER, mount, work, run=run_override or fake_run, ensure=lambda run: True,
                                   out=lines.append, home_parent=parent or tmp.name)
        return lines


class EmptyFolderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.parent = os.path.realpath(self.tmp.name)
        self.home = os.path.join(self.parent, container.PROBE_USER)
        os.makedirs(os.path.join(self.home, "sub"))
        for rel in ("a.txt", "sub/b.txt"):
            open(os.path.join(self.home, rel), "w").write("x")

    def call(self, folder, passwd=lambda: []):
        container._empty_folder(folder, parent=self.parent, passwd=passwd)

    def test_a_normal_probe_home_is_emptied_and_kept(self):
        os.symlink("/", os.path.join(self.home, "link"))
        self.call(self.home)
        self.assertEqual(os.listdir(self.home), [])
        self.assertTrue(os.path.isdir(self.home))

    def test_a_folder_not_under_the_expected_parent_is_refused(self):
        other = os.path.join(self.parent, "elsewhere", container.PROBE_USER)
        os.makedirs(other)
        open(os.path.join(other, "keep"), "w").close()
        self.call(other)
        self.assertEqual(os.listdir(other), ["keep"])

    def test_a_symlink_is_refused(self):
        real = os.path.join(self.parent, "real-home")
        os.makedirs(real)
        open(os.path.join(real, "keep"), "w").close()
        link = os.path.join(self.parent, "link-home", container.PROBE_USER)
        os.makedirs(os.path.dirname(link))
        os.symlink(real, link)
        self.call(link)
        self.assertEqual(os.listdir(real), ["keep"])

    def test_the_real_home_of_any_other_user_is_refused(self):
        other = types.SimpleNamespace(pw_name="somebody", pw_dir=self.home)
        self.call(self.home, passwd=lambda: [other])
        self.assertTrue(os.path.exists(os.path.join(self.home, "a.txt")))

    def test_the_probe_users_own_passwd_entry_does_not_block_it(self):
        own = types.SimpleNamespace(pw_name=container.PROBE_USER, pw_dir=self.home)
        self.call(self.home, passwd=lambda: [own])
        self.assertEqual(os.listdir(self.home), [])

    def test_a_passwd_database_that_cannot_be_read_refuses_the_delete(self):
        """G-0328, the guide on PR 505 point 4: no passwd layout to check against means no rmtree."""
        for error in (KeyError("getpwall"), OSError("no passwd"), ValueError("bad"), PermissionError("denied")):
            def broken(error=error):
                raise error
            self.call(self.home, passwd=broken)
            self.assertTrue(os.path.exists(os.path.join(self.home, "a.txt")), repr(error))
            self.assertTrue(os.path.exists(os.path.join(self.home, "sub", "b.txt")), repr(error))

    def test_a_folder_with_another_name_is_refused(self):
        odd = os.path.join(self.parent, "not-the-probe-user")
        os.makedirs(odd)
        open(os.path.join(odd, "keep"), "w").close()
        self.call(odd)
        self.assertEqual(os.listdir(odd), ["keep"])


class EmptyAfterFailedRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = os.path.join(self.tmp.name, container.PROBE_USER)
        os.makedirs(self.home)

    def test_the_home_is_empty_after_a_run_where_every_cli_fails(self):
        SharedScrubTests.probe(self, {}, home=self.home, parent=self.tmp.name)
        self.assertEqual(os.listdir(self.home), [])

    def test_the_home_is_empty_after_a_run_that_raises(self):
        def boom(argv, **kw):
            open(os.path.join(self.home, "cli-state"), "w").write("x")
            raise RuntimeError("the runner fell over")

        with self.assertRaises(RuntimeError):
            SharedScrubTests.probe(self, {}, home=self.home, run_override=boom, parent=self.tmp.name)
        self.assertEqual(os.listdir(self.home), [])


class RouteHelpTests(unittest.TestCase):
    HELP = (b"Usage: toy [options]\n  -p, --prompt <text>   the prompt\n  --model <id>   the model\n  --secret-dump   x\n"
            b"  -x, --execute <text>   run\n  --unrelated   nothing\n")

    def run_help(self):
        lines, calls = [], []

        def fake_run(argv, **kw):
            calls.append(argv)
            return Done(0, self.HELP)

        with mock.patch.object(routeprobe.shutil, "which", side_effect=lambda c: "/usr/bin/" + c):
            container.route_help(run=fake_run, ensure=lambda run: True, out=lines.append)
        return lines, calls

    def test_it_prints_only_the_flag_lines_of_the_route_options(self):
        lines, calls = self.run_help()
        text = "\n".join(lines)
        self.assertIn("route_help: kimi: -p, --prompt text", text)
        self.assertIn("route_help: amp: --model id", text)
        for word in ("--secret-dump", "--unrelated", "Usage:"):
            self.assertNotIn(word, text)

    def test_every_help_runs_as_the_throw_away_user_with_only_dash_dash_help(self):
        _, calls = self.run_help()
        self.assertTrue(calls)
        for argv in calls:
            self.assertEqual([os.path.basename(argv[0]), *argv[1:4]], ["runuser", "-u", container.PROBE_USER, "--"])
            self.assertEqual(argv[-1], "--help")

    def test_at_most_six_lines_per_cli(self):
        many = b"".join(b"  --model%d <id>   m\n" % i for i in range(20)) + b"  --model   m\n"
        lines = []
        with mock.patch.object(routeprobe.shutil, "which", side_effect=lambda c: "/usr/bin/" + c):
            container.route_help(run=lambda argv, **kw: Done(0, many), ensure=lambda run: True, out=lines.append)
        self.assertLessEqual(sum(1 for ln in lines if ln.startswith("route_help: kimi:")), 6)

    def test_a_flag_line_goes_through_the_same_scrub_as_every_other_printed_line(self):
        """G-0328, the guide on PR 505 point 3: one function guards every printed CLI line."""
        for secret in (LONG, JWT):
            help_text = ("  --model <id>   choose the model the request will use, the default is " + secret
                         + " and then many more plain words follow here so the line is not mostly secret\n").encode()
            lines = []
            with mock.patch.object(routeprobe.shutil, "which", side_effect=lambda c: "/usr/bin/" + c):
                container.route_help(run=lambda argv, h=help_text, **kw: Done(0, h), ensure=lambda run: True, out=lines.append)
            text = "\n".join(lines)
            self.assertIn("<redacted>", text)
            self.assertNotIn(secret, text)
            self.assertNotIn(secret[:20], text)

    def test_a_flag_line_that_is_mostly_secret_is_replaced_by_a_fixed_line(self):
        help_text = ("  --model " + LONG + LONG + "\n").encode()
        lines = []
        with mock.patch.object(routeprobe.shutil, "which", side_effect=lambda c: "/usr/bin/" + c):
            container.route_help(run=lambda argv, **kw: Done(0, help_text), ensure=lambda run: True, out=lines.append)
        text = "\n".join(lines)
        self.assertNotIn(LONG[:12], text)
        self.assertIn("route_help: kimi: a line was hidden by the scrub", text)

    def test_the_entrypoint_is_in_the_modal_file_and_names_only_plain_values(self):
        src = (REPO / "deploy" / "modal_projects.py").read_text(encoding="utf-8")
        self.assertIn("def route_help_container", src)
        self.assertRegex(src, r"@app\.local_entrypoint\(\)\ndef route_help\(")
        body = src[src.index("def route_help_container"):src.index("@app.local_entrypoint()\ndef route_help(")]
        self.assertIn("container.route_help(", body)
        self.assertIn("from deploy import container", body)
        for secret_word in ("Secret", "secrets="):
            self.assertNotIn(secret_word, body.split("def route_help_container")[0][-400:])


class DeployWorkflowRouteFlagsTests(unittest.TestCase):
    """Owner yes 2026-12-18: the deploy prints the flag lines of the route CLIs' help, and never fails because of it. It runs in
    the one step that reads the Modal token (tests/test_g0304_deploy.py pins that)."""

    def setUp(self):
        self.text = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
        start = self.text.index("- name: Deploy to Modal")
        self.step = self.text[start:self.text.index("- name: The deployed commit", start)]

    def test_the_deploy_step_keeps_the_modal_exit_code_and_warns_without_failing(self):
        """G-0328, the guide on PR 505 point 1: the exit code of `modal run`, not of `tee`, decides the warning."""
        self.assertIn("python -m modal run deploy/modal_projects.py::route_help", self.step)
        run_line = [ln for ln in self.step.splitlines() if "::route_help" in ln][0]
        self.assertTrue(run_line.rstrip().endswith("|| code=$?"), run_line)  # the shell runs with -e: the code must be caught
        self.assertNotIn("| tee", run_line)
        self.assertIn("code=0", self.step)
        self.assertIn('> "$RUNNER_TEMP/route_help.txt"', run_line)
        self.assertIn('cat "$RUNNER_TEMP/route_help.txt" | tee -a "$GITHUB_STEP_SUMMARY"', self.step)
        self.assertIn('::warning::route_help exited with code $code, the deploy above is not affected', self.step)
        self.assertLess(self.step.index("::route_help"), self.step.index("::warning::route_help"))
        self.assertLess(self.step.index("python -m modal deploy deploy/modal_projects.py"), self.step.index("::route_help"))
        self.assertLess(self.step.index('UMWAYI_DEPLOYED=yes'), self.step.index("::route_help"))

    def test_the_step_does_not_end_on_the_route_help_exit_code(self):
        tail = self.step[self.step.index("::warning::route_help"):]
        self.assertNotIn("exit $code", tail)
        self.assertNotIn("exit 1", tail)

    def test_the_token_is_still_read_in_one_step_only(self):
        self.assertEqual(self.text.count("secrets.MODAL_TOKEN_ID"), 1)
        self.assertEqual(self.text.count("secrets.MODAL_TOKEN_SECRET"), 1)

    def test_a_deploy_that_did_not_happen_runs_no_route_help(self):
        exit_at = self.step.index("exit 0")
        self.assertLess(exit_at, self.step.index("::route_help"))


if __name__ == "__main__":
    unittest.main()
