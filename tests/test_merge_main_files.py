"""W21, second file: the test file and ui scenarios of `python -m tools.merge_main`, moved out of
`tests/test_merge_main.py` on 2026-12-13. That file alone took about 12 minutes, more than a whole shard of six, and a
file cannot be split across shards. The base class, the seed and the helpers stay there and are used from here.
"""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

from tests import test_merge_main as base
from tests.test_merge_main import ENV, HAS_NODE, MergeMainBase, NEEDS_NODE, TEST_BODY, git, put, snapshot


def tearDownModule():
    base.tearDownModule()


class TestFileTests(MergeMainBase):
    def new_test(self, repo, name):
        put(repo, {f"tests/{name}": TEST_BODY}, f"add {name}")

    def checks(self, repo):
        for args in (("tools.ci_shards", "check"), ("tools.ci_map", "check"), ("tools.ci_map", "table", "--check")):
            r = self.py(repo, *args)
            self.assertEqual(r.returncode, 0, (args, r.stdout, r.stderr))

    def assertListedOnce(self, repo, *names):
        data = json.loads((repo / "tools" / "ci_shards.json").read_text(encoding="utf-8"))
        text = (repo / "tools" / "ci_shards.json").read_text(encoding="utf-8")
        for n in names:
            self.assertIn(f"tests/{n}", data["files"])
            self.assertEqual(text.count(f'"tests/{n}"'), 1)

    def test_two_branches_that_both_add_a_test_file_list_both_once(self):
        self.new_test(self.a, "test_w21_one.py")
        self.new_test(self.b, "test_w21_two.py")
        self.assertEqual(self.merge_main(self.a).returncode, 0)
        self.land(self.a)
        r = self.merge_main(self.b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^regenerated tools/ci_shards.json: stale")
        self.assertListedOnce(self.b, "test_w21_one.py", "test_w21_two.py")
        self.checks(self.b)
        self.assertEqual(git(self.b, "status", "--porcelain").stdout, "")

    def test_two_branches_that_each_updated_the_generated_files_by_hand_conflict_and_are_cleared(self):
        for repo, name in ((self.a, "test_w21_one.py"), (self.b, "test_w21_two.py")):
            self.new_test(repo, name)
            for args in (("tools.ci_shards", "assign-missing"), ("tools.ci_shards", "rebalance"), ("tools.ci_map", "update"), ("tools.ci_map", "table", "--write")):
                self.assertEqual(self.py(repo, *args).returncode, 0)
            git(repo, "add", "-A")
            git(repo, "commit", "-qm", f"generated for {name}")
        self.land(self.a)
        r = self.merge_main(self.b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for path in ("tools/ci_shards.json", "tools/ci_map_table.md"):
            text = (self.b / path).read_text(encoding="utf-8")
            self.assertNotIn("<<<<<<<", text, path)
        self.assertListedOnce(self.b, "test_w21_one.py", "test_w21_two.py")
        self.checks(self.b)
        self.assertEqual(git(self.b, "status", "--porcelain").stdout, "")
        self.assertEqual(len(git(self.b, "log", "-1", "--format=%P").stdout.split()), 2)

    def test_a_deleted_test_file_loses_its_entry(self):
        victim = "tests/test_exit_codes.py"
        git(self.b, "rm", "-q", victim)
        git(self.b, "commit", "-qm", "delete a test file")
        self.advance_main({"README.md": (self.a / "README.md").read_text(encoding="utf-8") + "\nA line.\n"})
        r = self.merge_main(self.b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn(victim, json.loads((self.b / "tools" / "ci_shards.json").read_text(encoding="utf-8"))["files"])
        self.checks(self.b)


class UiTests(MergeMainBase):
    def build_ui(self, repo):
        for argv in (["npm", "ci", "--ignore-scripts"], ["node", "build.mjs"]):
            r = subprocess.run(argv, cwd=repo / "ui", capture_output=True, text=True, env=ENV)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def two_branches_that_changed_ui_sources(self):
        """A changes one ui source and rebuilds, then lands. B changes another and does not rebuild: its build.json is stale."""
        for repo, name, rebuild in ((self.a, "ease", True), (self.b, "tier", False)):
            path = repo / "ui" / "src" / "engine" / f"{name}.js"
            path.write_text(path.read_text(encoding="utf-8") + f"\n// W22 test line in {name}\n", encoding="utf-8")
            if rebuild:
                self.build_ui(repo)
            git(repo, "add", "-A")
            git(repo, "commit", "-qm", f"change {name}")
        self.land(self.a)

    @NEEDS_NODE
    def test_two_branches_that_both_change_ui_sources_get_build_json_regenerated(self):
        self.two_branches_that_changed_ui_sources()
        self.assertNotEqual(self.py(self.b, "unittest", "tests.test_ui_package").returncode, 0)  # B did not rebuild
        r = self.merge_main(self.b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"(?m)^regenerated ui/dist/build.json: .*; ran npm ci --ignore-scripts \(in ui/\) then node build.mjs")
        data = json.loads((self.b / "ui" / "dist" / "build.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(data), ["cliMapPage", "files", "goalMapPage", "page"])  # no hash of the progress page (W38 added the committed goal map page)
        self.assertEqual(self.py(self.b, "unittest", "tests.test_ui_package").returncode, 0)
        self.assertEqual(git(self.b, "status", "--porcelain").stdout, "")  # the built progress page is ignored, not committed

    def test_node_missing_is_exit_3_and_the_tree_is_as_it_was(self):
        # a stale build.json needs node to regenerate. The scenario is built with the real node, run without it.
        if not HAS_NODE:
            self.skipTest("node is missing, so the conflict cannot be built here (CI has node)")
        self.two_branches_that_changed_ui_sources()
        before = snapshot(self.b)
        bare = Path(self.tmp.name) / "bare-path"
        bare.mkdir()
        (bare / "git").symlink_to(shutil.which("git"))
        r = self.merge_main(self.b, path=str(bare))
        self.assertUntouched(self.b, before, r, 3)
        self.assertIn("is not installed", r.stderr)
        self.assertIn("node and npm", r.stderr)


if __name__ == "__main__":
    unittest.main()
