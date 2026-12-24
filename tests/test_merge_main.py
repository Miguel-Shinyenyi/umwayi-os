"""W21: `python -m tools.merge_main` against real git in temporary folders.

Every scenario has a bare repository as origin (a folder on disk, no network) and two clones, A and B, that stand for two
parallel sessions. The repository under test is the committed tree of this repository, with the W21 tools laid over it, made
consistent once per class. A pushes first (the test does the push, merge_main never does); then B runs merge_main.

The ui scenarios need node and npm. When node is missing they are skipped and the reason is printed; CI has node.
Standard library only, and no network except what `npm ci` itself needs.
"""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
       "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid", "GIT_COMMITTER_NAME": "Test",
       "GIT_COMMITTER_EMAIL": "test@example.invalid", "PYTHONDONTWRITEBYTECODE": "1"}
HAS_NODE = bool(shutil.which("node") and shutil.which("npm"))
NEEDS_NODE = unittest.skipUnless(HAS_NODE, "node or npm is missing, so the ui scenarios are skipped (CI has node)")
if not HAS_NODE:
    print("test_merge_main: SKIPPED the ui scenarios because node or npm is missing", file=sys.stderr)
TEST_BODY = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_x(self):\n        pass\n"


def git(cwd, *args, check=True, env=None):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=env or ENV)
    if check and r.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed in {cwd}: {r.stderr}")
    return r


def snapshot(root):
    """Every file under the work tree (not .git) with its hash, plus HEAD and the porcelain status."""
    files = {}
    for p in sorted(Path(root).rglob("*")):
        rel = p.relative_to(root).as_posix()
        if rel == ".git" or rel.startswith(".git/") or "node_modules" in p.parts or not p.is_file():
            continue
        files[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return {"files": files, "head": git(root, "rev-parse", "HEAD").stdout, "status": git(root, "status", "--porcelain").stdout}


def put(repo, files, message):
    for rel, text in files.items():
        p = Path(repo) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    git(repo, "add", "--", *files)
    git(repo, "commit", "-qm", message)


def status_part(date="2026-11-14"):
    return f"date: {date}\npr: none\nwhat: {{what}}\ntests: none\n"


def limits_part(section, title):
    return f"section: {section}\ntitle: {title}\n\nA body for {title}.\n"


_SEED = {}


def build_seed():
    """The committed tree of this repository with the W21 tools laid over it, made consistent and committed as `main`.
    Built once for the whole module (W47c): every test only clones it (into a bare origin), so no test can change it."""
    if "path" not in _SEED:
        _SEED["dir"] = tempfile.TemporaryDirectory(prefix="umwayi-mm-")
        _SEED["path"] = _make_seed(Path(_SEED["dir"].name))
    return _SEED["path"]


def tearDownModule():
    if "dir" in _SEED:
        _SEED.pop("dir").cleanup()
        _SEED.pop("path", None)


def _shrink_status_log(seed):
    """Q-1222: drop every status part that has no limits part, then rebuild. The tests check merge behaviour, not the real
    log, and the real log sits just under the 600 line cap, so one more row there broke these tests."""
    keep = {p.name for p in (seed / "docs-parts" / "known-limits").glob("*.md")}
    for p in (seed / "docs-parts" / "status-log").glob("*.md"):
        if not p.name.startswith("00-") and p.name not in keep:
            p.unlink()
    r = subprocess.run([sys.executable, "-m", "umwayi", "goal", "docs", "build"], cwd=seed, capture_output=True, text=True, env=ENV)
    assert r.returncode == 0, ("docs build", r.stdout, r.stderr)


def _make_seed(base):
    seed = base / "seed"
    seed.mkdir()
    archive = subprocess.run(["git", "archive", "HEAD"], cwd=REPO, capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(seed)
    _shrink_status_log(seed)
    for name in ("generated_files.py", "generated_files.json", "merge_main.py", "ci_map.py", "ci_shards.py", "ci_map_table.md"):
        shutil.copy2(REPO / "tools" / name, seed / "tools" / name)
    for args in (("tools.ci_map", "update"), ("tools.ci_shards", "assign-missing"), ("tools.ci_shards", "rebalance"), ("tools.ci_map", "table", "--write")):
        r = subprocess.run([sys.executable, "-m", *args], cwd=seed, capture_output=True, text=True, env=ENV)
        assert r.returncode == 0, (args, r.stderr)
    git(seed, "init", "-q", "-b", "main")
    git(seed, "add", "-A")
    git(seed, "commit", "-qm", "seed")
    return seed


class MergeMainBase(unittest.TestCase):
    seed = None

    @classmethod
    def setUpClass(cls):
        cls.seed = build_seed()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="umwayi-mm-case-")
        self.addCleanup(self.tmp.cleanup)
        tmp = Path(self.tmp.name)
        self.origin = tmp / "origin.git"
        git(tmp, "clone", "-q", "--bare", str(self.seed), str(self.origin))
        self.a, self.b = tmp / "a", tmp / "b"
        for repo, branch in ((self.a, "branch-a"), (self.b, "branch-b")):
            git(tmp, "clone", "-q", str(self.origin), str(repo))
            git(repo, "checkout", "-q", "-b", branch)
        self.gitlog = tmp / "git.log"
        fake = tmp / "fakebin"
        fake.mkdir()
        real = shutil.which("git")
        (fake / "git").write_text(f'#!/bin/sh\necho "$@" >> "{self.gitlog}"\nexec "{real}" "$@"\n')
        (fake / "git").chmod(0o755)
        self.fakebin = fake

    def merge_main(self, repo, path=None, check_log=True):
        env = {**ENV, "PATH": f"{self.fakebin}{os.pathsep}{path if path is not None else ENV['PATH']}"}
        r = subprocess.run([sys.executable, "-m", "tools.merge_main"], cwd=repo, capture_output=True, text=True, env=env, timeout=900)
        if check_log and self.gitlog.exists():
            for line in self.gitlog.read_text().splitlines():
                words = line.split()
                self.assertFalse({"push", "reset", "clean", "--force", "-f"} & set(words), f"merge_main ran git {line}")
        return r

    def py(self, repo, *args):
        return subprocess.run([sys.executable, "-m", *args], cwd=repo, capture_output=True, text=True, env=ENV)

    def land(self, repo):
        """What the owner does after a session: the branch becomes main on origin."""
        git(repo, "push", "-q", "origin", "HEAD:main")

    def assertUntouched(self, repo, before, r, code):
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        self.assertEqual(snapshot(repo), before)
        self.assertFalse((Path(repo) / ".git" / "MERGE_HEAD").exists())

    def advance_main(self, files, message="main moves"):
        put(self.a, files, message)
        self.land(self.a)


class NothingToDoTests(MergeMainBase):
    def test_a_clean_up_to_date_tree_is_kept_and_nothing_is_committed(self):
        head = git(self.b, "rev-parse", "HEAD").stdout
        r = self.merge_main(self.b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(git(self.b, "rev-parse", "HEAD").stdout, head)
        for path in ("docs/status-log.md", "docs/KNOWN-LIMITS.md", "tools/ci_map.json", "tools/ci_shards.json", "tools/ci_map_table.md",
                     "ui/dist/build.json"):
            self.assertRegex(r.stdout, rf"(?m)^kept {re.escape(path)}: ")
        self.assertIn("already merged", r.stdout)

    def test_a_branch_behind_main_gets_a_merge_commit_and_no_second_commit(self):
        self.advance_main({"README.md": (self.a / "README.md").read_text(encoding="utf-8") + "\nA line from main.\n"})
        r = self.merge_main(self.b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(git(self.b, "log", "-1", "--format=%P").stdout.split()), 2)
        self.assertTrue(git(self.b, "log", "-1", "--format=%s").stdout.startswith("Merge"))
        self.assertEqual(git(self.b, "status", "--porcelain").stdout, "")
        self.assertIn("A line from main.", (self.b / "README.md").read_text(encoding="utf-8"))


class PartsTests(MergeMainBase):
    """Two branches that each add a status part and a limits part, and never run the build themselves."""

    def add_parts(self, repo, name, section):
        put(repo, {f"docs-parts/status-log/{name}.md": status_part().format(what=f"Task {name} is done."),
                   f"docs-parts/known-limits/{name}.md": limits_part(section, f"Limit of {name}")}, f"parts {name}")

    def test_two_branches_that_both_add_parts_get_both_rows_once_and_distinct_numbers_in_order(self):
        self.add_parts(self.a, "Wa-one", "Section one")
        self.add_parts(self.b, "Wb-two", "Section two")
        ra = self.merge_main(self.a)
        self.assertEqual(ra.returncode, 0, ra.stdout + ra.stderr)
        self.land(self.a)
        rb = self.merge_main(self.b)
        self.assertEqual(rb.returncode, 0, rb.stdout + rb.stderr)
        self.assertRegex(rb.stdout, r"(?m)^regenerated docs/status-log.md: ")
        self.assertRegex(rb.stdout, r"(?m)^regenerated docs/KNOWN-LIMITS.md: ")
        status = (self.b / "docs" / "status-log.md").read_text(encoding="utf-8")
        limits = (self.b / "docs" / "KNOWN-LIMITS.md").read_text(encoding="utf-8")
        self.assertEqual(status.count("Task Wa-one is done."), 1)
        self.assertEqual(status.count("Task Wb-two is done."), 1)
        numbers = {t: int(m.group(1)) for t in ("Limit of Wa-one", "Limit of Wb-two")
                   for m in [re.search(rf"^### (\d+)\. {t}$", limits, re.M)]}
        for title in ("Limit of Wa-one", "Limit of Wb-two"):
            self.assertEqual(len(re.findall(rf"^### \d+\. {title}$", limits, re.M)), 1)
        self.assertEqual(numbers["Limit of Wb-two"], numbers["Limit of Wa-one"] + 1)
        self.assertLess(limits.index("Limit of Wa-one"), limits.index("Limit of Wb-two"))
        self.assertEqual(self.py(self.b, "umwayi", "goal", "docs", "check").returncode, 0)
        self.assertEqual(git(self.b, "status", "--porcelain").stdout, "")
        subjects = git(self.b, "log", "--format=%s", "-3").stdout.splitlines()
        self.assertEqual(subjects[0], "regenerate generated files after merging main")
        self.assertTrue(subjects[1].startswith("Merge"), subjects)

    def test_w47a_two_branches_that_both_built_their_limits_part_get_distinct_numbers(self):
        # what happened on W26, W27, W33 and W37: each branch ran the build, so both parts carry the same number
        for repo, name in ((self.a, "Wa-one"), (self.b, "Wb-two")):
            self.add_parts(repo, name, f"Section {name}")
            self.assertEqual(self.py(repo, "umwayi", "goal", "docs", "build").returncode, 0)
            git(repo, "add", "-A")
            git(repo, "commit", "-qm", f"built {name}")
        same = [re.search(r"^number: (\d+)$", (r / "docs-parts" / "known-limits" / f"{n}.md").read_text(), re.M).group(1)
                for r, n in ((self.a, "Wa-one"), (self.b, "Wb-two"))]
        self.assertEqual(same[0], same[1])
        self.land(self.a)
        main_part = (self.a / "docs-parts" / "known-limits" / "Wa-one.md").read_bytes()
        r = self.merge_main(self.b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, rf"(?m)^renumbered docs-parts/known-limits/Wb-two.md: number {same[0]} is taken on main; ")
        self.assertEqual((self.b / "docs-parts" / "known-limits" / "Wa-one.md").read_bytes(), main_part)  # main's kept
        mine = re.search(r"^number: (\d+)$", (self.b / "docs-parts" / "known-limits" / "Wb-two.md").read_text(), re.M)
        self.assertEqual(int(mine.group(1)), int(same[0]) + 1)
        limits = (self.b / "docs" / "KNOWN-LIMITS.md").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(rf"^### {same[0]}\. ", limits, re.M)), 1)
        self.assertEqual(self.py(self.b, "umwayi", "goal", "docs", "check").returncode, 0)
        self.assertEqual(git(self.b, "status", "--porcelain").stdout, "")

    def test_w47a_a_branch_number_that_does_not_clash_is_left_alone(self):
        self.add_parts(self.b, "Wb-two", "Section two")
        self.assertEqual(self.py(self.b, "umwayi", "goal", "docs", "build").returncode, 0)
        git(self.b, "add", "-A")
        git(self.b, "commit", "-qm", "built")
        before = (self.b / "docs-parts" / "known-limits" / "Wb-two.md").read_bytes()
        self.advance_main({"README.md": (self.a / "README.md").read_text(encoding="utf-8") + "\nmain moves\n"})
        r = self.merge_main(self.b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("renumbered", r.stdout)
        self.assertEqual((self.b / "docs-parts" / "known-limits" / "Wb-two.md").read_bytes(), before)

    def test_a_conflict_in_the_status_log_is_cleared_by_the_build(self):
        # both branches ran the build for their own status part, so docs/status-log.md conflicts
        for repo, name in ((self.a, "Wa-one"), (self.b, "Wb-two")):
            put(repo, {f"docs-parts/status-log/{name}.md": status_part().format(what=f"Task {name} is done.")}, f"part {name}")
            self.assertEqual(self.py(repo, "umwayi", "goal", "docs", "build").returncode, 0)
            git(repo, "add", "-A")
            git(repo, "commit", "-qm", f"built {name}")
        self.land(self.a)
        r = self.merge_main(self.b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^regenerated docs/status-log.md: main's version taken")
        status = (self.b / "docs" / "status-log.md").read_text(encoding="utf-8")
        self.assertNotIn("<<<<<<<", status)
        self.assertEqual((status.count("Task Wa-one is done."), status.count("Task Wb-two is done.")), (1, 1))
        self.assertEqual(self.py(self.b, "umwayi", "goal", "docs", "check").returncode, 0)
        self.assertEqual(git(self.b, "status", "--porcelain").stdout, "")
        self.assertEqual(len(git(self.b, "log", "-1", "--format=%P").stdout.split()), 2)  # one merge commit


class RefusalTests(MergeMainBase):
    def test_a_conflict_in_a_file_that_is_not_generated_aborts_and_changes_nothing(self):
        readme = (self.a / "README.md").read_text(encoding="utf-8")
        put(self.a, {"README.md": readme + "\nline from A\n"}, "a edits readme")
        put(self.a, {"docs-parts/status-log/Wa.md": status_part().format(what="Task Wa is done.")}, "a part")
        self.assertEqual(self.py(self.a, "umwayi", "goal", "docs", "build").returncode, 0)
        git(self.a, "add", "-A")
        git(self.a, "commit", "-qm", "a built")
        put(self.b, {"README.md": readme + "\nline from B\n"}, "b edits readme")
        put(self.b, {"docs-parts/status-log/Wb.md": status_part().format(what="Task Wb is done.")}, "b part")
        self.assertEqual(self.py(self.b, "umwayi", "goal", "docs", "build").returncode, 0)
        git(self.b, "add", "-A")
        git(self.b, "commit", "-qm", "b built")
        self.land(self.a)
        before = snapshot(self.b)
        r = self.merge_main(self.b)
        self.assertUntouched(self.b, before, r, 3)
        self.assertIn("refused README.md", r.stderr)
        self.assertIn("Ask me first", r.stderr)
        self.assertNotIn("refused docs/status-log.md", r.stderr)  # a generated file that conflicts too is not what stops it

    def test_a_dirty_tree_is_refused_and_nothing_changes(self):
        self.advance_main({"README.md": (self.a / "README.md").read_text(encoding="utf-8") + "\nmain moves\n"})
        (self.b / "docs" / "testing.md").write_text("edited by the owner\n", encoding="utf-8")
        (self.b / "untracked.txt").write_text("mine\n", encoding="utf-8")
        before = snapshot(self.b)
        r = self.merge_main(self.b)
        self.assertUntouched(self.b, before, r, 3)
        self.assertIn("Ask me first", r.stderr)
        main_tip = git(self.a, "rev-parse", "HEAD").stdout.strip()
        self.assertNotEqual(git(self.b, "cat-file", "-e", main_tip, check=False).returncode, 0)  # not even fetched

    def test_a_staged_change_and_a_detached_head_are_refused(self):
        (self.b / "x.txt").write_text("x\n")
        git(self.b, "add", "x.txt")
        before = snapshot(self.b)
        self.assertUntouched(self.b, before, self.merge_main(self.b), 3)
        git(self.b, "rm", "-qf", "--cached", "x.txt")
        (self.b / "x.txt").unlink()
        git(self.b, "checkout", "-q", "--detach")
        before = snapshot(self.b)
        self.assertUntouched(self.b, before, self.merge_main(self.b), 3)

    def test_arguments_are_a_usage_error(self):
        r = subprocess.run([sys.executable, "-m", "tools.merge_main", "--push"], cwd=self.b, capture_output=True, text=True, env=ENV)
        self.assertEqual(r.returncode, 64)
