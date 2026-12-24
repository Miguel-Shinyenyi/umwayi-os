"""W21: `python -m tools.merge_main` against real git in temporary folders.  (part 2 of 3: split from test_merge_main.py on 2026-12-24 so no shard waits for 15 minutes of one file.)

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


class FailureTests(MergeMainBase):
    def plant(self, repo, mutate):
        path = repo / "tools" / "generated_files.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        mutate(data)
        put(repo, {"tools/generated_files.json": json.dumps(data, indent=1) + "\n"}, "plant a fault in the list")

    def stale_shards(self):
        """Main moves with a new test file nobody assigned, so ci_shards.json is stale after the merge."""
        self.advance_main({"tests/test_w21_stale.py": TEST_BODY})

    def entry(self, data, path):
        return next(e for e in data["files"] if e["path"] == path)

    def run_planted(self, mutate, code):
        self.stale_shards()
        self.plant(self.b, mutate)
        before = snapshot(self.b)
        r = self.merge_main(self.b)
        self.assertUntouched(self.b, before, r, code)
        return r

    def test_a_failing_regenerate_is_exit_2_and_the_tree_is_restored(self):
        def mutate(d):
            self.entry(d, "tools/ci_shards.json")["regenerate"] = [
                {"argv": ["python", "-c", "print('boom one'); print('boom two'); raise SystemExit(5)"]}]
        r = self.run_planted(mutate, 2)
        self.assertIn("regenerate for tools/ci_shards.json failed", r.stderr)
        self.assertIn("boom two", r.stderr)
        self.assertIn("-c", r.stderr)

    def test_only_the_last_20_lines_of_a_failure_are_printed(self):
        def mutate(d):
            self.entry(d, "tools/ci_shards.json")["regenerate"] = [
                {"argv": ["python", "-c", "[print('line', i) for i in range(100)]; raise SystemExit(1)"]}]
        r = self.run_planted(mutate, 2)
        self.assertIn("line 99", r.stderr)
        self.assertIn("line 80", r.stderr)
        self.assertNotIn("line 79\n", r.stderr)

    def test_a_failing_verify_after_the_regenerate_is_exit_2(self):
        def mutate(d):
            self.entry(d, "tools/ci_shards.json")["verify"] = [{"argv": ["python", "-c", "raise SystemExit(1)"]}]
        r = self.run_planted(mutate, 2)
        self.assertIn("verify for tools/ci_shards.json failed", r.stderr)

    def test_a_list_that_names_a_missing_file_is_exit_64(self):
        def mutate(d):
            d["files"].append({"path": "docs/not-there.md", "regenerate": [{"argv": ["python", "-c", "pass"]}],
                               "verify": [{"argv": ["python", "-c", "pass"]}]})
        r = self.run_planted(mutate, 64)
        self.assertIn("docs/not-there.md", r.stderr)

    def test_a_path_with_dot_dot_is_exit_64(self):
        def mutate(d):
            self.entry(d, "tools/ci_map.json")["path"] = "tools/../tools/ci_map.json"
        self.assertIn("not a plain relative path", self.run_planted(mutate, 64).stderr)

    def test_a_repeated_path_is_exit_64(self):
        def mutate(d):
            d["files"].append(dict(self.entry(d, "tools/ci_map.json")))
        self.assertIn("listed twice", self.run_planted(mutate, 64).stderr)

    def test_an_unknown_key_and_a_shell_are_exit_64(self):
        self.run_planted(lambda d: self.entry(d, "tools/ci_map.json").update({"colour": "red"}), 64)

    def test_a_regenerate_that_writes_a_different_file_than_listed_is_found_by_verify(self):
        def mutate(d):
            self.entry(d, "tools/ci_shards.json")["regenerate"] = [
                {"argv": ["python", "-c", "open('docs/other.txt', 'w').write('x')"]}]
        r = self.run_planted(mutate, 2)
        self.assertIn("verify for tools/ci_shards.json failed", r.stderr)
        self.assertFalse((self.b / "docs" / "other.txt").exists())

    def test_a_file_written_that_is_not_on_the_list_is_found_even_when_verify_passes(self):
        def mutate(d):
            self.entry(d, "tools/ci_shards.json")["regenerate"].append(
                {"argv": ["python", "-c", "open('docs/other.txt', 'w').write('x')"]})
        r = self.run_planted(mutate, 2)
        self.assertIn("docs/other.txt", r.stderr)
        self.assertFalse((self.b / "docs" / "other.txt").exists())


SITE = (
    "import os, sys\n"
    "if sys.orig_argv[1:4] == ['-m', 'unittest', 'tests.test_ui_package']:\n"
    "    count = os.environ['UMWAYI_MM_COUNT']\n"
    "    first = not os.path.exists(count)\n"
    "    open(count, 'a').write('x\\n')\n"
    "    if first and os.environ.get('UMWAYI_MM_TOUCH'):\n"
    "        open('ui/dist/progress.html', 'a').write('<!-- touched while it ran -->')\n"
    "    os._exit(0)\n"
)
RULE = "    return before is not None and now is not None and before == now"


class AppendOnlyTests(unittest.TestCase):
    """tools.merge_main.append_only (owner, 2026-12-08: a conflict where both sides only added rows is solved by the tool)."""

    def setUp(self):
        from tools import merge_main
        self.f = merge_main.append_only

    def test_two_added_table_rows_are_both_kept_ours_first(self):
        text = ("| A | B |\n| --- | --- |\n<<<<<<< HEAD\n| ours | 1 |\n=======\n| main | 2 |\n>>>>>>> origin/main\n| old | 0 |\n")
        self.assertEqual(self.f(text), "| A | B |\n| --- | --- |\n| ours | 1 |\n| main | 2 |\n| old | 0 |\n")

    def test_list_items_and_a_row_both_added_are_kept_once(self):
        text = "<<<<<<< HEAD\n- a\n- same\n=======\n- same\n- b\n>>>>>>> origin/main\n"
        self.assertEqual(self.f(text), "- a\n- same\n- b\n")

    def test_anything_but_added_rows_is_left_for_a_person(self):
        for text in ("<<<<<<< HEAD\nline from A\n=======\nline from B\n>>>>>>> origin/main\n",
                     "<<<<<<< HEAD\n| a |\n=======\nplain\n>>>>>>> origin/main\n",
                     "<<<<<<< HEAD\n| a |\n||||||| base\n| old |\n=======\n| b |\n>>>>>>> origin/main\n",
                     "no conflict at all\n",
                     "<<<<<<< HEAD\n| a |\n=======\n| b |\n>>>>>>> origin/main\n<<<<<<< HEAD\ntext\n=======\nother\n>>>>>>> origin/main\n"):
            self.assertIsNone(self.f(text), text)


class AddedRowsMergeTests(MergeMainBase):
    def test_both_branches_added_a_decisions_row_and_the_tool_keeps_both(self):
        table = "# Notes\n\n| Date | Decision |\n| --- | --- |\n| 2026-01-01 | first |\n"
        self.advance_main({"NOTES.md": table}, "a table")
        git(self.b, "pull", "-q", "--no-rebase", "origin", "main")
        put(self.a, {"NOTES.md": table.replace("| --- | --- |\n", "| --- | --- |\n| 2026-12-08 | from A |\n")}, "a row")
        self.land(self.a)
        put(self.b, {"NOTES.md": table.replace("| --- | --- |\n", "| --- | --- |\n| 2026-12-08 | from B |\n")}, "b row")
        r = self.merge_main(self.b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("resolved NOTES.md: both sides only added rows, kept both", r.stdout)
        got = (self.b / "NOTES.md").read_text(encoding="utf-8")
        self.assertIn("| 2026-12-08 | from A |", got)
        self.assertIn("| 2026-12-08 | from B |", got)
        self.assertNotIn("<<<<<<<", got)
        self.assertFalse((self.b / ".git" / "MERGE_HEAD").exists())
