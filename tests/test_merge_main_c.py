"""W21: `python -m tools.merge_main` against real git in temporary folders.  (part 3 of 3, same split.)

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


class SkipUiVerifyTests(MergeMainBase):
    """W47d. The final pass skips the ui verify when no file of its path list changed since it passed, and runs it
    otherwise. A stand-in for `python -m unittest tests.test_ui_package` (a sitecustomize in PYTHONPATH) counts the runs
    and passes at once, so no scenario runs the real ui tests. The planted faults are copies of merge_main.py with the
    one rule of `same_state` changed: each must make a scenario fail."""

    def setUp(self):
        super().setUp()
        site = Path(self.tmp.name) / "site"
        site.mkdir()
        (site / "sitecustomize.py").write_text(SITE, encoding="utf-8")
        self.count = Path(self.tmp.name) / "count.txt"
        path = os.pathsep.join(filter(None, [str(site), ENV.get("PYTHONPATH", "")]))
        patch = mock.patch.dict(ENV, {"PYTHONPATH": path, "UMWAYI_MM_COUNT": str(self.count)})
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(lambda: ENV.pop("UMWAYI_MM_TOUCH", None))

    def runs(self):
        return len(self.count.read_text().split()) if self.count.exists() else 0

    def merge_counting(self, repo=None, plant=None):
        repo = repo or self.b
        if plant is not None:
            path = repo / "tools" / "merge_main.py"
            source = path.read_text(encoding="utf-8")
            self.assertIn(RULE, source)
            path.write_text(source.replace(RULE, plant), encoding="utf-8")
            git(repo, "commit", "-qam", "planted fault")
        if self.count.exists():
            self.count.unlink()
        r = self.merge_main(repo)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def touch_while_it_runs(self):
        ENV["UMWAYI_MM_TOUCH"] = "1"

    def unreadable(self):
        os.mkfifo(self.b / "ui" / "dist" / "pipe")  # a file of a kind the state cannot be read from

    # rule 1: a ui file changed, so the verify runs again
    def test_a_ui_file_changed_since_the_verify_passed_runs_it_again(self):
        self.touch_while_it_runs()
        r = self.merge_counting()
        self.assertEqual(self.runs(), 2)
        self.assertNotIn("skipped the last verify", r.stdout)

    def test_planted_fault_always_skip_is_caught_by_the_changed_file_scenario(self):
        self.touch_while_it_runs()
        self.merge_counting(plant="    return True")
        self.assertEqual(self.runs(), 1)  # the scenario above expects 2, so it would fail

    # rule 2: no ui file changed, so the second verify is skipped
    def test_no_ui_file_changed_skips_the_second_verify_and_says_so(self):
        r = self.merge_counting()
        self.assertEqual(self.runs(), 1)
        self.assertRegex(r.stdout, r"(?m)^skipped the last verify of python -m unittest tests\.test_ui_package: ")
        self.assertRegex(r.stdout, r"(?m)^kept ui/dist/build\.json: ")

    def test_planted_fault_never_skip_is_caught_by_the_unchanged_scenario(self):
        self.merge_counting(plant="    return False")
        self.assertEqual(self.runs(), 2)  # the scenario above expects 1, so it would fail

    # rule 3: the tool cannot tell, so the verify runs
    def test_a_state_that_cannot_be_read_does_not_skip(self):
        self.unreadable()
        r = self.merge_counting()
        self.assertEqual(self.runs(), 2)
        self.assertNotIn("skipped the last verify", r.stdout)

    def test_planted_fault_unknown_read_as_unchanged_is_caught_by_the_cannot_tell_scenario(self):
        self.unreadable()
        self.merge_counting(plant="    return before == now")
        self.assertEqual(self.runs(), 1)  # the scenario above expects 2, so it would fail


class StateOfTests(unittest.TestCase):
    """W47d: the path list, the state and the one rule, without a merge."""

    def setUp(self):
        sys.path.insert(0, str(REPO))
        self.addCleanup(sys.path.remove, str(REPO))
        from tools import merge_main
        self.mm = merge_main
        self.tmp = tempfile.TemporaryDirectory(prefix="umwayi-mm-state-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "tools").mkdir()
        self.cmd = {"argv": ["python", "-m", "unittest", "tests.test_x"], "cwd": ""}

    def list_in_ci_map(self, text):
        (self.root / "tools" / "ci_map.json").write_text(text, encoding="utf-8")

    def test_the_path_list_is_the_one_ci_map_holds_for_that_test(self):
        self.list_in_ci_map(json.dumps({"python": {"tests/test_x.py": ["a", "ui"]}}))
        self.assertEqual(self.mm.verify_paths(self.root, self.cmd), ["a", "ui"])
        real = json.loads((REPO / "tools" / "ci_map.json").read_text(encoding="utf-8"))["python"]["tests/test_ui_package.py"]
        self.assertEqual(self.mm.verify_paths(REPO, {"argv": ["python", "-m", "unittest", "tests.test_ui_package"], "cwd": ""}), real)

    def test_no_list_means_cannot_tell(self):
        self.assertIsNone(self.mm.verify_paths(self.root, self.cmd))  # no ci_map.json
        self.list_in_ci_map("{not json")
        self.assertIsNone(self.mm.verify_paths(self.root, self.cmd))
        self.list_in_ci_map(json.dumps({"python": {"tests/test_y.py": ["a"]}}))
        self.assertIsNone(self.mm.verify_paths(self.root, self.cmd))  # no entry for this test
        self.list_in_ci_map(json.dumps({"python": {"tests/test_x.py": []}}))
        self.assertIsNone(self.mm.verify_paths(self.root, self.cmd))
        self.list_in_ci_map(json.dumps({"python": {"tests/test_x.py": ["a"]}}))
        for argv, cwd in ((["python", "-m", "tools.ci_map", "check"], ""), (["node", "build.mjs"], ""),
                          (["python", "-m", "unittest", "tests.test_x"], "ui")):
            self.assertIsNone(self.mm.verify_paths(self.root, {"argv": argv, "cwd": cwd}))

    def test_the_state_changes_with_content_and_not_with_a_rewrite_of_the_same_bytes(self):
        (self.root / "ui").mkdir()
        f = self.root / "ui" / "a.js"
        f.write_text("one", encoding="utf-8")
        before = self.mm.state_of(self.root, ["ui", "missing.txt"])
        f.write_text("one", encoding="utf-8")
        self.assertEqual(self.mm.state_of(self.root, ["ui", "missing.txt"]), before)
        f.write_text("two", encoding="utf-8")
        self.assertNotEqual(self.mm.state_of(self.root, ["ui", "missing.txt"]), before)
        (self.root / "missing.txt").write_text("x", encoding="utf-8")
        self.assertNotEqual(self.mm.state_of(self.root, ["ui", "missing.txt"]), before)

    def test_a_file_of_another_kind_cannot_be_read(self):
        (self.root / "ui").mkdir()
        os.mkfifo(self.root / "ui" / "pipe")
        self.assertIsNone(self.mm.state_of(self.root, ["ui"]))

    def test_only_two_known_equal_states_are_the_same(self):
        self.assertTrue(self.mm.same_state("a", "a"))
        self.assertFalse(self.mm.same_state("a", "b"))
        self.assertFalse(self.mm.same_state(None, None))
        self.assertFalse(self.mm.same_state("a", None))
        self.assertFalse(self.mm.same_state(None, "a"))


class SourceGuardTests(unittest.TestCase):
    def test_merge_main_never_pushes_forces_or_resets(self):
        import ast
        source = (REPO / "tools" / "merge_main.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        docstrings = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and node.body and isinstance(node.body[0], ast.Expr) \
                    and isinstance(node.body[0].value, ast.Constant) and isinstance(node.body[0].value.value, str):
                docstrings.add(id(node.body[0].value))
        words = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings}
        for forbidden in ("push", "reset", "--hard", "--force", "-f", "-fd", "--force-with-lease", "clean", "rebase", "stash"):
            self.assertNotIn(forbidden, words)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
                self.assertNotRegex(node.value, r"\b(push|reset|rebase)\b|--hard|--force|git clean", node.value)

    def test_no_em_dash_in_the_new_files(self):
        for name in ("tools/merge_main.py", "tools/generated_files.py", "tools/generated_files.json", "tests/test_merge_main.py", "tests/test_merge_main_files.py",
                     "tests/test_generated_files.py"):
            self.assertNotIn("\u2014", (REPO / name).read_text(encoding="utf-8"), name)


if __name__ == "__main__":
    unittest.main()


class RenumberBothOnMainTests(unittest.TestCase):
    """2026-12-09: two parts that landed on main separately (PRs 304 and 320) both carried number 363, and main failed the docs
    build. The merge tool now gives the number up on every such part but the first by name."""

    class AllOnMain:
        def run(self, *args):
            return subprocess.CompletedProcess(args, 0, "", "")

    def part(self, folder, name, number):
        (folder / f"{name}.md").write_text(f"section: S\ntitle: T {name}\nnumber: {number}\n\nBody of {name}.\n", encoding="utf-8")

    def test_the_second_of_two_parts_on_main_with_the_same_number_gives_its_number_up(self):
        from tools import merge_main
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            folder = root / "docs-parts" / "known-limits"
            folder.mkdir(parents=True)
            self.part(folder, "G-0024-T-01", 363)
            self.part(folder, "G-0027-T-01", 363)
            self.part(folder, "G-0030-T-01", 364)
            lines = merge_main.renumber_clashes(self.AllOnMain(), root)
            self.assertEqual(len(lines), 1, lines)
            self.assertIn("G-0027-T-01.md", lines[0])
            self.assertIn("number: 363", (folder / "G-0024-T-01.md").read_text())
            self.assertNotIn("number:", (folder / "G-0027-T-01.md").read_text())
            self.assertIn("number: 364", (folder / "G-0030-T-01.md").read_text())
