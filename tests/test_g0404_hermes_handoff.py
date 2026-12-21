"""G-0404 (owner's yes, 2026-12-21: "yes build option A into 536"): Hermes runs from one data root in the image. A wrapper fixes
the data root and turns off the lazy dependency sync, the build check runs a real command as two users, and a slice hands the
tree to the project user and carries the Hermes sign in between the login folder and the data root. No network, no real
Hermes. The sign in bytes in these tests are planted words, never a credential."""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from deploy import container, imagecmds  # noqa: E402

CHAIN = imagecmds._HERMES_CHAIN
PLANT_A = b"planted-login-bytes-a"
PLANT_B = b"planted-login-bytes-b"


class ImageChainTests(unittest.TestCase):
    def test_the_wrapper_fixes_the_data_root_and_the_sync_switch_and_execs_the_launcher(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "hermes"
            printf = next(x for x in CHAIN.split(" && ") if x.startswith("printf "))
            r = subprocess.run(["sh", "-c", 'bin=/some/launcher; ' + printf.split(" > ")[0] + f" > {out}"],
                               capture_output=True, text=True, check=False)
            self.assertEqual(r.returncode, 0, r.stderr)
            text = out.read_text(encoding="utf-8")
        self.assertEqual(text.splitlines()[0], "#!/bin/sh")
        self.assertIn("HERMES_HOME=/opt/hermes/home", text)
        self.assertIn("HERMES_DISABLE_LAZY_INSTALLS=1", text)
        self.assertIn('exec /some/launcher "$@"', text)

    def test_the_wrapper_is_the_program_on_the_path_and_the_cleanup_removes_it(self):
        self.assertIn("> /usr/local/bin/hermes", CHAIN)
        self.assertIn("rm -f /usr/local/bin/hermes", imagecmds.HERMES_CLEANUP)
        self.assertIn("rm -rf /opt/hermes", imagecmds.HERMES_CLEANUP)

    def test_the_build_check_is_a_real_command_run_as_the_installer_then_as_another_user_after_a_chown(self):
        self.assertNotIn(" --help", CHAIN)  # --help and --version return before the dependency check
        as_installer = CHAIN.index(f"runuser -u {imagecmds.HERMES_USER} -- env HOME=/opt/hermes HERMES_HOME=/opt/hermes/home /usr/local/bin/hermes auth list")
        chown = CHAIN.index("chown -R nobody /opt/hermes")
        as_nobody = CHAIN.index("runuser -u nobody -- env HOME=/tmp /usr/local/bin/hermes auth list")
        self.assertLess(as_installer, chown)
        self.assertLess(chown, as_nobody)
        self.assertIn("runuser -u nobody -- env HOME=/tmp /usr/local/bin/hermes --version >> " + imagecmds.BUILD_INFO, CHAIN)

    def test_the_commit_pin_the_installer_check_and_the_no_pipe_rule_still_hold(self):
        self.assertIn(f"--commit {imagecmds.HERMES_COMMIT}", CHAIN)
        self.assertLess(CHAIN.index("sha256sum -c -"), CHAIN.index("bash /tmp/hermes-install.sh"))
        self.assertIsNone(re.search(r"\|\s*(ba|z)?sh\b", CHAIN))
        for bad in ("wget", "latest"):
            self.assertNotIn(bad, CHAIN)

    def test_the_line_is_still_guarded_and_passes_a_shell_syntax_check(self):
        line = imagecmds.HERMES_COMMANDS[0]
        self.assertTrue(line.endswith(f"echo 'hermes not installed at build' >> {imagecmds.BUILD_INFO} ); true"))
        r = subprocess.run(["sh", "-n", "-c", line], capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.hermes = self.root / "opt-hermes"
        self.home = self.root / "home-toy"
        self.home.mkdir()
        self.project = types.SimpleNamespace(id="toy", user="umwayi-toy", home=str(self.home))
        patch = mock.patch.object(container, "HERMES_DIR", str(self.hermes))
        patch.start()
        self.addCleanup(patch.stop)
        self.lines, self.calls = [], []

    def out(self, text):
        self.lines.append(text)

    def run_ok(self, argv, **kw):
        self.calls.append(list(argv))
        return 0

    def run_bad(self, argv, **kw):
        self.calls.append(list(argv))
        return 1

    def login_file(self, data):
        folder = self.home / ".hermes"
        folder.mkdir(exist_ok=True)
        (folder / "auth.json").write_bytes(data)
        return folder / "auth.json"


class HandoffTests(Base):
    def test_with_no_install_it_says_so_and_runs_nothing(self):
        self.assertEqual(container.hermes_handoff(self.project, self.run_ok, self.out), "absent")
        self.assertEqual(self.lines, ["project toy: Hermes: not installed"])
        self.assertEqual(self.calls, [])

    def test_with_an_install_it_hands_the_tree_to_the_project_user_and_says_who(self):
        (self.hermes / "home").mkdir(parents=True)
        self.assertEqual(container.hermes_handoff(self.project, self.run_ok, self.out), "handed")
        self.assertEqual(self.calls, [["chown", "-R", "umwayi-toy:umwayi-toy", str(self.hermes)]])
        self.assertEqual(self.lines, ["project toy: Hermes: install handed to umwayi-toy"])

    def test_the_sign_in_of_the_login_folder_is_copied_into_the_data_root_with_mode_600(self):
        (self.hermes / "home").mkdir(parents=True)
        self.login_file(PLANT_A)
        container.hermes_handoff(self.project, self.run_ok, self.out)
        target = self.hermes / "home" / "auth.json"
        self.assertEqual(target.read_bytes(), PLANT_A)
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        self.assertTrue(all(PLANT_A.decode() not in line for line in self.lines))

    def test_with_no_sign_in_in_the_login_folder_nothing_is_copied(self):
        (self.hermes / "home").mkdir(parents=True)
        container.hermes_handoff(self.project, self.run_ok, self.out)
        self.assertFalse((self.hermes / "home" / "auth.json").exists())

    def test_a_chown_that_fails_says_so_and_never_raises(self):
        self.hermes.mkdir()
        self.assertEqual(container.hermes_handoff(self.project, self.run_bad, self.out), "failed")
        self.assertEqual(self.lines, ["project toy: Hermes: hand off failed (chown)"])

    def test_a_runner_that_raises_is_caught(self):
        self.hermes.mkdir()

        def boom(argv, **kw):
            raise RuntimeError("no root")
        self.assertEqual(container.hermes_handoff(self.project, boom, self.out), "failed")
        self.assertEqual(self.lines, ["project toy: Hermes: hand off failed (error)"])

    def test_a_sign_in_that_cannot_be_copied_is_named_and_the_chown_still_runs(self):
        self.hermes.mkdir()
        (self.hermes / "home").write_bytes(b"a file where a folder should be")
        self.login_file(PLANT_A)
        self.assertEqual(container.hermes_handoff(self.project, self.run_ok, self.out), "failed")
        self.assertEqual(self.lines, ["project toy: Hermes: hand off failed (login_copy)"])
        self.assertEqual(len(self.calls), 1)


class KeepTests(Base):
    def setUp(self):
        super().setUp()
        (self.hermes / "home").mkdir(parents=True)
        self.source = self.hermes / "home" / "auth.json"

    def test_a_refreshed_sign_in_is_copied_back_into_the_login_folder(self):
        login = self.login_file(PLANT_A)
        self.source.write_bytes(PLANT_B)
        self.assertTrue(container.hermes_keep(self.project))
        self.assertEqual(login.read_bytes(), PLANT_B)
        self.assertEqual(login.stat().st_mode & 0o777, 0o600)

    def test_an_unchanged_sign_in_is_not_copied(self):
        self.login_file(PLANT_A)
        self.source.write_bytes(PLANT_A)
        self.assertFalse(container.hermes_keep(self.project))

    def test_with_no_login_folder_nothing_is_created(self):
        self.source.write_bytes(PLANT_B)
        self.assertFalse(container.hermes_keep(self.project))
        self.assertFalse((self.home / ".hermes").exists())

    def test_with_no_install_it_returns_false_and_never_raises(self):
        self.login_file(PLANT_A)
        self.assertFalse(container.hermes_keep(self.project))  # no auth.json in the data root

    def test_the_end_of_a_slice_keeps_the_refresh_before_it_collects(self):
        order = []
        with mock.patch.object(container, "hermes_keep", side_effect=lambda p: order.append("keep")), \
                mock.patch.object(container.login_store, "collect", side_effect=lambda b, h: order.append("collect") or {}), \
                mock.patch.object(container.login_store, "remove", side_effect=lambda h: order.append("remove")):
            container._end_logins(self.project, str(self.root), None, lambda: None, self.out)
        self.assertEqual(order, ["keep", "collect", "remove"])


class OrderInTheSliceTests(unittest.TestCase):
    def test_the_hand_off_comes_after_the_logins_are_installed_and_before_anything_starts_as_the_user(self):
        text = (REPO / "deploy" / "container.py").read_text(encoding="utf-8")
        body = text[text.index("def run_slice("):]
        self.assertLess(body.index("login_store.install("), body.index("hermes_handoff(project, run, out)"))
        self.assertLess(body.index("hermes_handoff(project, run, out)"), body.index("child_environ(project, environ)"))
        self.assertLess(body.index("hermes_handoff(project, run, out)"), body.index('"git", "config", "--global"'))

    def test_the_login_folder_of_hermes_stays_a_whole_folder_login_path(self):
        from deploy import snapshot
        self.assertEqual(snapshot.LOGIN_PATHS["hermes"], (".hermes",))


if __name__ == "__main__":
    unittest.main()
