"""What git needs under the Seatbelt profile, found by the first enforced run (2026-12-08): the null and terminal devices, the Xcode git
shim's cache in the user's own temp folder, and no global or system git config. Profile text and source checks here; the real git probe
runs on a Mac only."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from umwayi import agents, seatbelt as sb


class ProfileGitTests(unittest.TestCase):
    def test_the_devices_and_the_xcrun_cache_are_allowed_and_nothing_wider(self):
        p = sb.profile(["/usr"], ["/w"])
        self.assertIn('(allow file-read* file-write* (literal "/dev/null") (literal "/dev/zero") (literal "/dev/tty"))', p)
        self.assertIn('(allow file-read* file-write* (regex #"^/private/var/folders/[^/]+/[^/]+/T/xcrun_db"))', p)
        self.assertNotIn('(subpath "/dev")', p)
        self.assertNotIn('(subpath "/private/var/folders")', p)

    def test_a_confined_start_gives_git_no_global_or_system_config(self):
        src = Path(agents.__file__).read_text(encoding="utf-8")
        block = src.split('if getattr(self, "confine_tmp", None):', 1)[1].split("if enforced and self.mode != LOGIN", 1)[0]
        self.assertIn('env["GIT_CONFIG_GLOBAL"] = os.devnull', block)
        self.assertIn('env["GIT_CONFIG_NOSYSTEM"] = "1"', block)


@unittest.skipUnless(sys.platform == "darwin" and sb.available() and shutil.which("git"), "a Mac with sandbox-exec and git")
class RealGitTests(unittest.TestCase):
    def test_git_runs_in_a_plain_repo_inside_the_write_folder(self):
        top = tempfile.mkdtemp(prefix="umwayi-sbgit-")
        self.addCleanup(shutil.rmtree, top, True)
        work, tmp = os.path.join(top, "work"), os.path.join(top, "tmp")
        os.makedirs(work), os.makedirs(tmp)
        env = {"PATH": "/usr/bin:/bin", "HOME": os.environ.get("HOME", "/"), "TMPDIR": tmp, "GIT_CONFIG_GLOBAL": os.devnull,
               "GIT_CONFIG_NOSYSTEM": "1"}
        git = "/usr/bin/git" if os.path.exists("/usr/bin/git") else shutil.which("git")
        read = sb.SYSTEM_READ + (os.path.realpath(os.path.dirname(git)),)
        write = (os.path.realpath(work), os.path.realpath(tmp))
        for cmd in (["init", "-q", "-b", "main"], ["status", "--short"]):
            p = subprocess.run(sb.argv(read, write, [git, "-C", os.path.realpath(work), *cmd]), env=env, capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr[-300:])


if __name__ == "__main__":
    unittest.main()
