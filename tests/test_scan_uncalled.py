"""The scan's uncalled check (rule u): a public function a merged pull request added that nothing calls.

Each test builds a small real git repo under a temp dir: an initial commit, a feature branch, a real
`--no-ff` merge with a pull request message. Standard library and umwayi only.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from datetime import date as _date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from umwayi import scan as _scan  # noqa: E402


def git(root, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e.invalid",
                    *args], cwd=root, check=True, capture_output=True, text=True)


def write(root, rel, text):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class UncalledBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="umwayi-uncalled-")
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q")

    def tearDown(self):
        self._tmp.cleanup()

    def commit_all(self, message):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", message)

    def merge_feature(self, number):
        git(self.root, "checkout", "-q", "-b", "feature")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "the feature")
        git(self.root, "checkout", "-q", "-")
        git(self.root, "merge", "-q", "--no-ff", "feature",
            "-m", f"Merge pull request #{number} from feature")

    def budget(self):
        return _scan.Budget(deadline_s=60, max_files=2000)

    def today(self):
        return _date.today().isoformat()

    def names(self, findings):
        return sorted(f["name"] for f in findings)


class UncalledFoundTests(UncalledBase):
    def test_a_merged_branch_with_one_wired_and_one_lonely_function_finds_only_lonely(self):
        write(self.root, "umwayi/alpha.py", "def wired():\n    return 1\n")
        write(self.root, "umwayi/use.py", "from umwayi.alpha import wired\n\nprint(wired())\n")
        self.commit_all("base")
        git(self.root, "checkout", "-q", "-b", "feature")
        write(self.root, "umwayi/beta.py", "def lonely():\n    return 1\n\n\ndef called():\n    return 2\n")
        write(self.root, "umwayi/use.py", "from umwayi.alpha import wired\nfrom umwayi.beta import called\n\n"
                                          "print(wired(), called())\n")
        write(self.root, "tests/test_beta.py", "from umwayi.beta import lonely\n\n\ndef test_lonely():\n"
                                                "    assert lonely() == 1\n")
        self.commit_all("the feature")
        git(self.root, "checkout", "-q", "-")
        git(self.root, "merge", "-q", "--no-ff", "feature",
            "-m", "Merge pull request #7 from feature")
        findings = _scan.find_uncalled(self.root, self.budget(), self.today())
        self.assertEqual(self.names(findings), ["lonely"])
        only = findings[0]
        self.assertEqual(only["key"], "uncalled:umwayi/beta.py:lonely")
        self.assertIn("added by pull request 7", only["detail"])
        title = _scan._row_title(only)
        self.assertLessEqual(len(title), 200)
        self.assertNotIn("|", title)

    def test_a_renamed_definition_that_stays_wired_is_not_found(self):
        write(self.root, "umwayi/alpha.py", "def wired():\n    return 1\n")
        write(self.root, "umwayi/use.py", "from umwayi.alpha import wired\n\nprint(wired())\n")
        self.commit_all("base")
        git(self.root, "checkout", "-q", "-b", "feature")
        write(self.root, "umwayi/alpha.py", "def wired2():\n    return 1\n")
        write(self.root, "umwayi/use.py", "from umwayi.alpha import wired2\n\nprint(wired2())\n")
        self.commit_all("rename")
        git(self.root, "checkout", "-q", "-")
        git(self.root, "merge", "-q", "--no-ff", "feature",
            "-m", "Merge pull request #8 from feature")
        findings = _scan.find_uncalled(self.root, self.budget(), self.today())
        self.assertEqual([f for f in findings if f["name"] in ("wired", "wired2")], [])

    def test_a_project_with_no_merges_finds_nothing(self):
        write(self.root, "umwayi/alpha.py", "def lonely():\n    return 1\n")
        self.commit_all("base")
        findings = _scan.find_uncalled(self.root, self.budget(), self.today())
        self.assertEqual(findings, [])

    def test_a_git_failure_invents_no_finding_and_prints_one_fixed_line(self):
        import tempfile as _tf
        with _tf.TemporaryDirectory(prefix="umwayi-nogit-") as other:
            (Path(other) / "umwayi").mkdir()
            said = []
            findings = _scan.find_uncalled(other, self.budget(), self.today(), out=said.append)
            self.assertEqual(findings, [])
            self.assertEqual(said, [_scan.UNCALLED_LINE])

    def test_dunder_all_and_getattr_and_cli_entry_points_are_skipped(self):
        write(self.root, "umwayi/alpha.py", "def wired():\n    return 1\n")
        write(self.root, "umwayi/use.py", "from umwayi.alpha import wired\n\nprint(wired())\n")
        self.commit_all("base")
        git(self.root, "checkout", "-q", "-b", "feature")
        write(self.root, "umwayi/beta.py", "__all__ = [\"exported\"]\n\n\ndef exported():\n    return 1\n\n\n"
                                            "def __dunder():\n    return 2\n\n\ndef reached():\n    return 3\n")
        write(self.root, "umwayi/tool_cli.py", "def main():\n    print(1)\n")
        write(self.root, "umwayi/use.py", "from umwayi.alpha import wired\n\n"
                                          "print(wired(), getattr(__import__(\"umwayi.beta\", fromlist=[\"x\"]), "
                                          "\"reached\"))\n")
        self.commit_all("the feature")
        git(self.root, "checkout", "-q", "-")
        git(self.root, "merge", "-q", "--no-ff", "feature",
            "-m", "Merge pull request #9 from feature")
        findings = _scan.find_uncalled(self.root, self.budget(), self.today())
        self.assertEqual(findings, [])


class UncalledQueueTests(UncalledBase):
    def test_running_twice_with_scan_fixes_on_queues_only_once(self):
        write(self.root, "rules.yaml", "rules: []\n")
        write(self.root, "tools/ci_shards.json", '{"shards": 1, "files": {}}')
        write(self.root, "umwayi/alpha.py", "def wired():\n    return 1\n")
        write(self.root, "umwayi/use.py", "from umwayi.alpha import wired\n\nprint(wired())\n")
        self.commit_all("base")
        git(self.root, "checkout", "-q", "-b", "feature")
        write(self.root, "umwayi/beta.py", "def lonely():\n    return 1\n")
        self.commit_all("the feature")
        git(self.root, "checkout", "-q", "-")
        git(self.root, "merge", "-q", "--no-ff", "feature",
            "-m", "Merge pull request #11 from feature")
        write(self.root, "autonomy.yaml", "scan_fixes: true\n")
        first = _scan.run(self.root, today=self.today())
        keys = [f["key"] for f in first["findings"] if f["kind"] == "uncalled"]
        self.assertEqual(keys, ["uncalled:umwayi/beta.py:lonely"])
        self.assertTrue(any(first["rows_added"]), first["rows_added"])
        self.assertIn("uncalled:umwayi/beta.py:lonely",
                      _scan.load_state(self.root).get("rows", {}))
        from datetime import timedelta as _td
        tomorrow = (_date.today() + _td(days=1)).isoformat()
        second = _scan.run(self.root, today=tomorrow)
        self.assertEqual(second["rows_added"], [])


if __name__ == "__main__":
    unittest.main()
