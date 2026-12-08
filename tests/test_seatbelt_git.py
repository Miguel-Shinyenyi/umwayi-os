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
        self.assertIn('"GIT_CONFIG_KEY_0": "core.excludesFile", "GIT_CONFIG_VALUE_0": os.devnull', block)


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
        env.update({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.excludesFile", "GIT_CONFIG_VALUE_0": os.devnull})
        for cmd in (["init", "-q", "-b", "main"], ["status", "--short"]):
            p = subprocess.run(sb.argv(read, write, [git, "-C", os.path.realpath(work), *cmd]), env=env, capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr[-300:])
            self.assertNotIn("unable to access", p.stderr)  # no warning a tester could read as a doubt


if __name__ == "__main__":
    unittest.main()


class GitReadsTests(unittest.TestCase):
    """confine.git_reads (owner, Q-r4 option A): a task worktree's helper may read the root's .git, never its hooks, never write it."""

    def setUp(self):
        from umwayi import confine
        self.confine = confine
        top = os.path.realpath(tempfile.mkdtemp(prefix="umwayi-gitreads-"))
        self.addCleanup(shutil.rmtree, top, True)
        self.root, self.wt = os.path.join(top, "root"), os.path.join(top, "root-worktrees", "g-0001-t-01")
        os.makedirs(os.path.join(self.root, ".git", "worktrees", "g-0001-t-01"))
        os.makedirs(self.wt)

    def point(self, target):
        with open(os.path.join(self.wt, ".git"), "w", encoding="utf-8") as f:
            f.write(f"gitdir: {target}\n")

    def test_a_worktree_reads_its_admin_folder_and_the_shared_parts_only(self):
        self.point(os.path.join(self.root, ".git", "worktrees", "g-0001-t-01"))
        got = self.confine.git_reads(self.wt, self.root)
        common = os.path.join(self.root, ".git")
        self.assertIn(os.path.join(common, "worktrees", "g-0001-t-01"), got)
        self.assertEqual(got - {os.path.join(common, "worktrees", "g-0001-t-01")},
                         {os.path.join(common, n) for n in ("objects", "refs", "HEAD", "packed-refs", "config", "info")})
        self.assertNotIn(os.path.join(common, "hooks"), got)
        self.assertNotIn(common, got)

    def test_anything_else_gives_nothing(self):
        self.assertEqual(self.confine.git_reads(self.wt, self.root), set())  # no .git file
        for target in ("/elsewhere/.git/worktrees/x", os.path.join(self.root, ".git"), os.path.join(self.root, ".git", "worktrees")):
            self.point(target)
            self.assertEqual(self.confine.git_reads(self.wt, self.root), set(), target)
        with open(os.path.join(self.wt, ".git"), "w", encoding="utf-8") as f:
            f.write("not a pointer\n")
        self.assertEqual(self.confine.git_reads(self.wt, self.root), set())

    def test_run_paths_never_makes_the_roots_git_writable(self):
        os.makedirs(os.path.join(self.root, ".git", "objects"))
        self.point(os.path.join(self.root, ".git", "worktrees", "g-0001-t-01"))
        tmp = tempfile.mkdtemp(prefix="umwayi-gitreads-tmp-")
        self.addCleanup(shutil.rmtree, tmp, True)
        reads, writes = self.confine.run_paths(sys.executable, self.wt, self.root, tmp, None, sys.executable, os.getcwd(),
                                               system_read=sb.SYSTEM_READ)
        self.assertIn(os.path.join(self.root, ".git", "objects"), reads)
        self.assertFalse(any(w == self.root or w.startswith(self.root + "/") for w in writes), writes)

    def test_a_confined_git_status_takes_no_optional_lock(self):
        src = Path(agents.__file__).read_text(encoding="utf-8")
        self.assertIn('env["GIT_OPTIONAL_LOCKS"] = "0"', src)
