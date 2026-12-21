"""G-0324: the faults the owner's detail probe showed on Modal (2026-12-18): the probe user had no home, its scratch folder
was closed to it, the image lacked libsecret, kimi and amp were given flags their CLIs do not have, and a failed route
printed no reason. The Modal run is the only proof of the real fix; these tests pin what the code now does."""
from __future__ import annotations

import os
import pathlib
import stat
import tempfile
import unittest
from unittest import mock

from deploy import container, logins
from umwayi import routeprobe, routetable

REPO = pathlib.Path(__file__).resolve().parents[1]
OWNER = "b763290f3fab2d3d"


def setUpModule():
    """G-0427: kimi and amp are off by default (the free rule); these tests still exercise their probe code."""
    from unittest import mock as _mock
    patch = _mock.patch("deploy.container.cli_on", return_value=True)
    patch.start()
    unittest.addModuleCleanup(patch.stop)


class Done:
    def __init__(self, code, out=b""):
        self.returncode, self.stdout = code, out


class ProbeUserTests(unittest.TestCase):
    def test_the_probe_user_is_made_with_a_real_home_it_owns(self):
        calls = []

        def run(argv, **kw):
            calls.append(list(argv))
            return Done(0)

        with mock.patch.object(container, "user_exists", return_value=False):
            self.assertTrue(container.ensure_probe_user(run))
        self.assertEqual(calls, [["useradd", "--create-home", "--shell", "/bin/sh", container.PROBE_USER]])

    def test_an_existing_probe_user_is_left_alone(self):
        run = mock.Mock()
        with mock.patch.object(container, "user_exists", return_value=True):
            self.assertTrue(container.ensure_probe_user(run))
        run.assert_not_called()


class ProbeFolderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mount = os.path.join(self.tmp.name, "logins")
        self.work = os.path.join(self.tmp.name, "work")
        os.makedirs(self.work)
        base = os.path.join(self.mount, OWNER)
        for rel in (".copilot/state", ".kimi-code/x"):
            path = os.path.join(base, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write("x")
        self.lines, self.modes, self.cwds = [], [], []

    def run_probe(self, outputs=None, pw_dir=None):
        entry = mock.Mock(pw_uid=4242, pw_gid=4242)
        entry.pw_dir = pw_dir if pw_dir is not None else mock.Mock()  # a Mock is not a path: the scratch home is used

        def fake_run(argv, **kw):
            if not self.modes:
                scratch = os.path.dirname(kw["cwd"])
                self.modes.append(stat.S_IMODE(os.stat(scratch).st_mode))
            self.cwds.append(kw["cwd"])
            tool = os.path.basename(argv[argv.index("--") + 1])
            out = (outputs or {}).get(tool, b"not signed in\n")
            return Done(1, out)

        with mock.patch("pwd.getpwnam", return_value=entry), mock.patch("os.chown"), \
                mock.patch.object(routeprobe.shutil, "which", side_effect=lambda c: "/usr/bin/" + c):
            return container.probe_routes(OWNER, self.mount, self.work, run=fake_run, ensure=lambda run: True,
                                          out=self.lines.append, home_parent=self.tmp.name)

    def test_the_scratch_folder_can_be_walked_through_but_not_listed(self):
        self.run_probe()
        self.assertTrue(self.modes)
        mode = self.modes[0]
        self.assertEqual(mode & 0o111, 0o111, "every user needs x on the scratch folder to reach the cwd inside it")
        self.assertEqual(mode & 0o044, 0, "nobody else may list or read it")

    def test_a_real_passwd_home_is_where_the_logins_are_put_and_it_is_emptied_afterwards(self):
        home = os.path.join(self.tmp.name, container.PROBE_USER)
        os.makedirs(home)
        seen = []
        orig = container.login_store.install

        def spy(mount, h, *a, **kw):
            seen.append(h)
            return orig(mount, h, *a, **kw)

        with mock.patch.object(container.login_store, "install", side_effect=spy):
            self.run_probe(pw_dir=home)
        self.assertEqual(seen, [home])
        self.assertEqual(os.listdir(home), [], "nothing of a login or of a CLI's own state stays in the probe home")

    def test_a_home_that_is_not_the_probe_users_is_never_emptied(self):
        other = os.path.join(self.tmp.name, "somebody-else")
        os.makedirs(other)
        keep = os.path.join(other, "keep.txt")
        open(keep, "w").close()
        self.run_probe(pw_dir=other)
        self.assertTrue(os.path.exists(keep))

    def test_a_failed_route_prints_each_attempt_and_masked_lines(self):
        out = self.run_probe(outputs={"kimi": b"error: unknown option '--print'\nsecond line must not show\n"})
        text = "\n".join(self.lines)
        self.assertIn("probe_routes: kimi: failed", text)
        self.assertIn("probe_routes: kimi: attempt model=default exit=1 timed_out=False", text)
        self.assertIn("probe_routes: kimi: output line 1: \"error: unknown option '--print'\"", text)
        self.assertIn('probe_routes: kimi: output line 2: "second line must not show"', text)  # G-0328: up to three lines now
        self.assertFalse(out["kimi"]["ok"])

    def test_the_one_line_is_masked_and_dropped_when_it_is_mostly_a_secret(self):
        secret = b"sk" + b"A1b2" * 12
        out_masked = self.run_probe(outputs={"kimi": b"user someone@example.test sent " + secret + b" here\n"})
        text = "\n".join(self.lines)
        self.assertNotIn("someone@example.test", text)
        self.assertNotIn(secret.decode(), text)
        self.lines.clear()
        self.run_probe(outputs={"kimi": secret + b"\n"})
        self.assertNotIn("probe_routes: kimi: output line", "\n".join(self.lines))
        self.assertIn("probe_routes: kimi: attempt", "\n".join(self.lines))
        self.assertTrue(out_masked)

    def test_at_most_three_lines_of_output_per_cli_are_printed(self):
        self.run_probe(outputs={"kimi": b"one\ntwo\nthree\nfour\nfive\n", "copilot": b"alpha\nbeta\n"})
        text = "\n".join(self.lines)
        self.assertEqual(sum(1 for ln in self.lines if "kimi: output line" in ln), 3)
        self.assertEqual(sum(1 for ln in self.lines if "copilot: output line" in ln), 2)
        for word in ("four", "five"):
            self.assertNotIn(word, text)

    def test_a_refused_folder_says_why_and_is_skipped(self):
        os.symlink("/etc/hostname", os.path.join(self.mount, OWNER, ".copilot", "link"))
        self.run_probe()
        self.assertIn("probe_routes: copilot: login folder refused (symlink), skipped", self.lines)


class RouteFlagTests(unittest.TestCase):
    """Read from each CLI's own `--help` on 2026-12-18 (kimi 2.10.1, amp 0.0.1797508834-gd564a8, the versions the image pins)."""

    def test_kimi_runs_one_prompt_with_dash_p_and_no_print_flag(self):
        r = routetable.ROUTES
        self.assertEqual(routetable.command_argv(r["kimi"], "k", None, "P"), ["k", "-p", "P"])
        self.assertEqual(routetable.command_argv(r["kimi"], "k", "m1", "P"), ["k", "-m", "m1", "-p", "P"])

    def test_amp_takes_the_model_with_dash_dash_model_because_dash_m_is_its_mode(self):
        r = routetable.ROUTES
        argv = routetable.command_argv(r["amp"], "a", "openai/gpt-6-luna", "P")
        self.assertIn("--model", argv)
        self.assertNotIn("-m", argv)
        self.assertEqual(argv[argv.index("--model") + 1], "openai/gpt-6-luna")
        self.assertEqual(argv[-2:], ["-x", "P"])

    def test_the_route_table_is_still_valid(self):
        self.assertEqual(routetable.validate(), [])


class ImageTests(unittest.TestCase):
    TEXT = (REPO / "deploy" / "modal_projects.py").read_text(encoding="utf-8")

    def test_libsecret_is_in_the_image_for_amp_droid_and_vibe(self):
        self.assertIn('"libsecret-1-0"', self.TEXT)
        self.assertLess(self.TEXT.index('"libsecret-1-0"'), self.TEXT.index("imagecmds.NODE_COMMANDS"))


if __name__ == "__main__":
    unittest.main()
