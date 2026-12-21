"""G-0403 (owner's yes, 2026-12-21: "yes edit them for cursor grok and hermes append to PR 536, lets install them and ensure
they all work"): Cursor Agent, Grok and Hermes Agent are in the Modal image. Cursor is a checked download, Grok an exact npm
version, Hermes the second named exception. The Cursor and Hermes lines are guarded: a failure leaves the program absent and
the build goes on. These tests read the lines and run the Cursor unpack and the guard on fake files. No network, no real build."""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from deploy import imagecmds, snapshot  # noqa: E402
from tests import test_g0313_g0314 as base  # noqa: E402

MODAL = (REPO / "deploy" / "modal_projects.py").read_text(encoding="utf-8")


def sh(line, env=None):
    return subprocess.run(["sh", "-c", line], capture_output=True, text=True, env=env, timeout=60, check=False)


class CursorLineTests(unittest.TestCase):
    def test_the_url_the_checksum_and_the_version_belong_together(self):
        self.assertRegex(imagecmds.CURSOR_SHA256, r"^[0-9a-f]{64}$")
        self.assertIn(f"/lab/{imagecmds.CURSOR_VERSION}/linux/x64/{imagecmds.CURSOR_FILE}", imagecmds.CURSOR_URL)
        self.assertTrue(imagecmds.CURSOR_URL.startswith("https://downloads.cursor.com/"))
        line = imagecmds.CURSOR_COMMANDS[0]
        self.assertIn(f'echo "{imagecmds.CURSOR_SHA256}  /tmp/{imagecmds.CURSOR_FILE}" | sha256sum -c -', line)
        self.assertLess(line.index("sha256sum -c -"), line.index("tar --strip-components=1"))

    def test_the_chain_ends_with_the_program_starting_and_the_file_is_deleted(self):
        chain = imagecmds.CURSOR_COMMANDS[0].split(" ) || ")[0]
        self.assertIn("agent --version > /dev/null && rm -f /tmp/" + imagecmds.CURSOR_FILE, chain)
        self.assertIn("/usr/local/bin/agent", chain)
        self.assertIn("/usr/local/bin/cursor-agent", chain)


class CursorUnpackTests(base.Sandbox):
    def archive(self, members):
        path = self.root / "cursor.tar.gz"
        base.tar_of(path, members)
        return str(path)

    def test_the_archive_is_unpacked_with_one_folder_stripped_and_both_names_start(self):
        r = self.run_line(imagecmds.CURSOR_UNPACK, file=self.archive({"dist/cursor-agent": base.program("cursor-2026")}))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.root / "opt" / "cursor-agent" / "cursor-agent").exists())
        for name in ("agent", "cursor-agent"):
            self.assertTrue((self.bin / name).is_symlink(), name)

    def test_an_archive_without_the_launcher_fails_the_unpack(self):
        r = self.run_line(imagecmds.CURSOR_UNPACK, file=self.archive({"dist/other": base.program("x")}))
        self.assertNotEqual(r.returncode, 0)

    def test_a_launcher_that_will_not_start_fails_the_unpack(self):
        r = self.run_line(imagecmds.CURSOR_UNPACK, file=self.archive({"dist/cursor-agent": b"#!/bin/sh\nexit 3\n"}))
        self.assertNotEqual(r.returncode, 0)


class GuardTests(unittest.TestCase):
    def test_a_failing_chain_exits_zero_cleans_up_and_writes_the_not_installed_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            info = f"{tmp}/info/build-info.txt"
            part = Path(tmp) / "partial"
            line = imagecmds.guarded("toy", f"mkdir -p {part} && false", f"rm -rf {part}", info=info)
            r = sh(line)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertFalse(part.exists())
            self.assertEqual(Path(info).read_text(encoding="utf-8").strip(), "toy not installed at build")

    def test_a_working_chain_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            info = f"{tmp}/info/build-info.txt"
            r = sh(imagecmds.guarded("toy", "true", "false", info=info))
            self.assertEqual(r.returncode, 0)
            self.assertFalse(Path(info).exists())

    def test_the_real_lines_are_guarded_and_name_themselves(self):
        for name, lines in (("cursor", imagecmds.CURSOR_COMMANDS), ("hermes", imagecmds.HERMES_COMMANDS)):
            self.assertEqual(len(lines), 1)
            self.assertTrue(lines[0].startswith("mkdir -p /opt/umwayi-os; ( "), name)
            self.assertTrue(lines[0].endswith(f"echo '{name} not installed at build' >> {imagecmds.BUILD_INFO} ); true"), name)

    def test_the_guarded_lines_pass_a_shell_syntax_check(self):
        for line in imagecmds.CURSOR_COMMANDS + imagecmds.HERMES_COMMANDS:
            r = subprocess.run(["sh", "-n", "-c", line], capture_output=True, text=True, check=False)
            self.assertEqual(r.returncode, 0, r.stderr)


class HermesAndGrokTests(unittest.TestCase):
    def test_the_installer_hash_is_64_hex_and_the_commit_pin_is_40_hex(self):
        self.assertRegex(imagecmds.HERMES_INSTALLER_SHA256, r"^[0-9a-f]{64}$")
        self.assertRegex(imagecmds.HERMES_COMMIT, r"^[0-9a-f]{40}$")
        line = imagecmds.HERMES_COMMANDS[0]
        self.assertIn(f"--commit {imagecmds.HERMES_COMMIT}", line)
        self.assertIn(f'echo "{imagecmds.HERMES_INSTALLER_SHA256}  /tmp/hermes-install.sh" | sha256sum -c -', line)

    def test_the_installer_is_checked_before_it_runs_as_an_unprivileged_user_with_no_browser(self):
        line = imagecmds.HERMES_COMMANDS[0]
        self.assertLess(line.index("sha256sum -c -"), line.index("bash /tmp/hermes-install.sh"))
        self.assertIn(f"runuser -u {imagecmds.HERMES_USER} --", line)
        for word in ("--skip-browser", "--non-interactive", "--no-gateway-service"):
            self.assertIn(word, line)
        self.assertIn("--version >> " + imagecmds.BUILD_INFO, line)  # G-0404: the version is read as another user, through the wrapper

    def test_grok_is_an_exact_npm_version(self):
        self.assertRegex(MODAL, r'\("@xai-official/grok", "1\.0\.116"\)')

    def test_no_new_line_pipes_a_download_into_a_shell(self):
        for line in imagecmds.CURSOR_COMMANDS + imagecmds.HERMES_COMMANDS:
            self.assertIsNone(re.search(r"\|\s*(ba|z)?sh\b", line), line)
            self.assertNotIn("wget", line)
            self.assertNotIn("latest", line)

    def test_the_login_folder_of_hermes_is_a_whole_folder_login_path(self):
        self.assertEqual(snapshot.LOGIN_PATHS["hermes"], (".hermes",))
        self.assertIn(".hermes", snapshot.LOGIN_EXCLUDES)


if __name__ == "__main__":
    unittest.main()
