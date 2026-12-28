"""G-0715f (guide G-0408, review notes of PR 580): the verbatim ask excerpt, the confinement of allowed_tests, the prune guarantees with bytes, and
`Owner stop: yes` as the first line of a pull request body that touches a guard file. Scratch roots and scratch git repos; no network, no helper.
The ask excerpt, `confine_tests`, the bytes figure and `stop_first` fail on the old code (proven on a git archive of the base)."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from deploy import prune, shadow
from tests.test_g0714b_owner_decisions import TODAY, Scratch
from umwayi import goalpr, goalrun, openq, pinning, research, taskqueue

SENTENCE = ("If any of the controllers in either phase reject the request, the entire request is rejected immediately and an error is returned "
            "to the end-user.")
GUARDS = [".github/workflows/tests.yml", ".github/anything.py", "rules.yaml", "agents.yaml", "units.yaml", "autonomy.yaml", "guidance.yaml",
          "credits.yaml", "jobs.yaml", "umwayi-self/main-goal.md", "queue.md", "deploy/projects.json", "umwayi/panel.py", "umwayi/guardask.py",
          "tools/ci_map_extra.py"]


class AskExcerpt(Scratch):
    def test_the_stored_item_is_the_fetched_sentence_with_its_url(self):
        taskqueue.add_row(self.root, "task", "seed row", "x", TODAY, True)
        openq.file_ask_ended(self.root, "G-M0001", "T-01", "deadline_passed", TODAY, environ={"UMWAYI_RESEARCH": "1"})
        items = research.load(self.root)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["excerpt"], SENTENCE)
        self.assertEqual(items[0]["source"], "https://kubernetes.io/docs/reference/access-authn-authz/admission-controllers/")
        self.assertNotIn("silence", items[0]["excerpt"])  # the old text added a gloss of umwayi that the page does not hold


class ConfineTests(unittest.TestCase):
    def test_a_test_file_is_allowed(self):
        self.assertEqual(pinning.confine_tests(["tests/test_a.py", "tests/goal/test_b.py", "tests/owner_yes.py"]),
                         ["tests/test_a.py", "tests/goal/test_b.py", "tests/owner_yes.py"])

    def test_no_guard_class_is_allowed_even_when_named_under_tests(self):
        bad = GUARDS + ["tests/.github/x.py", "tests/rules.yaml", "tests/../rules.yaml", "/tests/test_a.py", "tests/a.txt", "docs/test_a.py",
                        "tests/units.yaml", "tests/queue.md", "tests/jobs.yaml", "tests/main-goal.md", "tests/credits.yaml"]
        for p in bad:
            self.assertEqual(pinning.confine_tests([p]), [], p)

    def test_allowed_tests_of_a_run_drops_a_forbidden_path_a_diff_or_a_fix_names(self):
        tmp = tempfile.mkdtemp(prefix="g715f")
        self.addCleanup(shutil.rmtree, tmp, True)
        stub = NS(worktree=tmp, root=tmp, base="b", fix={"publish": True, "names": ["x"]}, packet=NS(files=("lib/a.py",)))
        stub.allowed_tests = lambda refresh=False: goalrun._Run.allowed_tests(stub, refresh)
        got = [".github/workflows/t.yml", "tests/test_ok.py", "rules.yaml", "deploy/projects.json", "umwayi/panel.py"]
        with mock.patch.object(goalrun, "GIT", NS(count_ahead=lambda *a: 0)), mock.patch.object(pinning, "pin_files", lambda *a, **k: got), \
                mock.patch.object(pinning, "failed_entries", lambda *a, **k: [{"test": "queue.md"}]), \
                mock.patch.dict(os.environ, {"UMWAYI_NEARBY": "1"}):
            self.assertEqual(goalrun._Run.allowed_tests(stub), ["tests/test_ok.py"])
            self.assertEqual(goalrun._Run.scope_files(stub), ("lib/a.py", "tests/test_ok.py"))


class PruneScratch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="g715f-prune-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.store, self.home, self.root = self.base / "store", self.base / "home", self.base / "home" / "root"
        self.now = 2_000_000_000.0
        self.out = []
        self.keep = []
        for d in (self.store / "sessions" / "u-a", self.home, self.root / ".umwayi" / "goals" / "G-M0001"):
            d.mkdir(parents=True)
        for path in (self.root / "LOGBOOK.md", self.root / ".umwayi" / "logbook.md", self.root / ".umwayi" / "logbook.verified",
                     self.root / ".umwayi" / "logbook-2.json", self.store / "LOGBOOK.md", self.store / "logins" / "u-a" / "auth.json",
                     self.store / "logins" / "u-a" / "session.db", self.root / "logins" / "u-b" / "state.db", self.store / "volume" / "data.bin",
                     self.store / "other" / "old.db", self.store / "sessions" / "u-a" / "auth.json", self.store / "sessions" / "u-a" / "my.token",
                     self.root / ".umwayi" / "goals" / "G-M0001" / "T-01.json", self.root / ".umwayi" / "goals" / "G-M0001" / "T-01.notes.txt",
                     self.root / "queue.md", self.store / "snap-notes.txt"):
            self.make(path, 40, 400)
            self.keep.append(path)

    def make(self, path, size, days):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
        os.utime(path, (self.now - days * 86400, self.now - days * 86400))
        return path

    def old_files(self):
        self.make(self.store / "sessions" / "u-a" / "old.db", 3000, 90)
        self.make(self.root / ".umwayi" / "goals" / "G-M0001" / "T-01.outside.patch", 500, 90)

    def test_only_the_fixed_kinds_go_and_nothing_else_is_touched(self):
        self.old_files()
        prune.run_store(self.store, self.home, self.out.append, now=self.now)
        prune.run_home(self.root, self.home, self.out.append, now=self.now, environ={"MODAL_IS_REMOTE": "1"})
        self.assertFalse((self.store / "sessions" / "u-a" / "old.db").exists())
        for path in self.keep:
            self.assertTrue(path.exists(), path)  # logbook, logbook.verified, logins, a volume path, any name outside the list

    def test_the_umwayi_prune_zero_word_turns_it_all_off(self):
        self.old_files()
        env = {"UMWAYI_PRUNE": "0", "MODAL_IS_REMOTE": "1"}
        self.assertEqual(prune.run_store(self.store, self.home, self.out.append, now=self.now, environ=env), 0)
        self.assertEqual(prune.run_home(self.root, self.home, self.out.append, now=self.now, environ=env), 0)
        self.assertEqual(self.out, [])
        self.assertTrue((self.store / "sessions" / "u-a" / "old.db").exists())
        self.assertTrue((self.root / ".umwayi" / "goals" / "G-M0001" / "T-01.outside.patch").exists())

    def test_each_prune_says_one_line_with_counts_and_bytes(self):
        self.old_files()
        prune.run_store(self.store, self.home, self.out.append, now=self.now)
        prune.run_home(self.root, self.home, self.out.append, now=self.now, environ={"MODAL_IS_REMOTE": "1"})
        self.assertEqual(self.out, ["Prune: removed 1 files 0.0 MB (3000 bytes) of kind sessions",
                                    "Prune: removed 1 files 0.0 MB (500 bytes) of kind outside"])

    def test_the_planned_paths_are_all_under_the_allow_list(self):
        self.old_files()
        planned = [p for p, _n in prune.plan_sessions(self.store, self.now) + prune.plan_snapshots(self.store, self.now)
                   + prune.plan_outside(self.root, self.now)]
        self.assertEqual(sorted(Path(p).name for p in planned), ["T-01.outside.patch", "old.db"])
        for p in planned:
            self.assertNotRegex(p.lower(), r"logbook|logins|volume")

    def test_a_link_out_of_the_roots_is_not_followed(self):
        outside = self.make(self.base / "elsewhere" / "LOGBOOK.md", 10, 400)
        link = self.store / "sessions" / "u-a" / "ln.db"
        os.symlink(outside, link)
        os.utime(link, (self.now - 90 * 86400, self.now - 90 * 86400), follow_symlinks=False)
        prune.run_store(self.store, self.home, self.out.append, now=self.now)
        self.assertTrue(outside.exists())
        self.assertTrue(os.path.islink(link))


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), "-c", "user.email=a@b.c", "-c", "user.name=t", *args], check=True, capture_output=True,
                          text=True).stdout.strip()


class NoOwnerStopLine(unittest.TestCase):
    """G-0718a (owner order 2026-12-27: no owner stop pull requests in shadow mode): umwayi no longer writes `Owner stop: yes` as the first line
    of its own pull request for a guard file, and nothing reads that line to hold a pull request back."""

    def test_the_old_helpers_are_gone(self):  # old code: stop_first, guard_paths and changed_paths
        for name in ("stop_first", "guard_paths", "changed_paths", "STOP_FIRST", "STOP_UNREAD"):
            self.assertFalse(hasattr(goalpr, name), name)

    def test_a_green_clean_pull_request_is_ready_whatever_its_body_says(self):
        facts = {"state": "OPEN", "draft": False, "green": True, "merge_state": "CLEAN", "owner_stop": True}
        self.assertEqual(shadow.own_pr_word(facts), ("ready", ""))


if __name__ == "__main__":
    unittest.main()
