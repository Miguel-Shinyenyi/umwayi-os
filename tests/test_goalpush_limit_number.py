"""G-0128: `goalpush.merge_open` gives the task's own known-limits part the next free number when its number is taken.

The set up of tests/goal/test_goal_loop_conflict.py, plus a repo with the docs builder: git, the merge tool and the docs
build are real, `origin` is a local bare repo and GitHub is faked. Nothing uses the network.
"""

import json
import shutil
import unittest

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from tests.goal import test_goal_loop_conflict as lc
from tests.goal.fakeroot import REPO as SOURCE_REPO
from umwayi import goaldocs, goalpush

OWN = "docs-parts/known-limits/G-0001-T-01.md"
OTHER = "docs-parts/known-limits/G-0000-T-09.md"
BAD = {"docs-parts/known-limits/bad.md": "not a part\n"}  # the docs build refuses it, so the merge tool fails
GENERATED = json.dumps({"version": 1, "files": [
    {"path": path, "regenerate": [{"argv": ["python", "-m", "umwayi", "goal", "docs", "build"]}],
     "verify": [{"argv": ["python", "-m", "umwayi", "goal", "docs", "check"]}], "writes": ["docs-parts"]}
    for path in (goaldocs.STATUS_FILE, goaldocs.LIMITS_FILE)]}) + "\n"
DOCS = {
    "docs-parts/status-log/00-head.md": "# Status log\n\n## Purpose\n\nText.\n\n## Current state\n\n"
                                        "| date | PR | what | tests |\n| --- | --- | --- | --- |\n",
    "docs-parts/status-log/00-rows.md": "",
    "docs-parts/status-log/00-tail.md": "A blank count means none.\n\n## Decisions log\n\nText.\n\n"
                                        "## Open questions\n\nNone.\n",
    "docs-parts/known-limits/00-base.md": "# Known limits\n",
}
STATUS = "date: 2026-11-13\npr: none\nwhat: Another piece.\ntests: none\n"


def part(title, number):
    return f"section: New limits\ntitle: {title}\nnumber: {number}\n\nThe body of {title}\n"


class DocsRoot(cs.CmdCase):
    """Commits the umwayi package and built docs before the set up of the conflict case runs."""

    def setUp(self):
        super().setUp()
        shutil.copytree(SOURCE_REPO / "umwayi", self.root / "umwayi", ignore=shutil.ignore_patterns("__pycache__"),
                        dirs_exist_ok=True)  # the shared set up already made the folder
        for name, text in DOCS.items():
            self.write(self.root, name, text)
        self.assertEqual(goaldocs.build(self.root).code, 0)
        rs.git(self.root, "add", "umwayi", "docs", "docs-parts")
        rs.git(self.root, "-c", "user.name=test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
               "commit", "-q", "-m", "the docs")


class Case(lc.Case, DocsRoot):
    theirs = {"other.txt": "from main\n"}
    on_branch = {OWN: part("mine", 213), OTHER: part("another", 213),
                 "docs-parts/status-log/G-0000-T-09.md": STATUS}

    def write(self, top, name, text):
        super().write(top, name, GENERATED if name == "tools/generated_files.json" else text)

    def setUp(self):
        super().setUp()
        rs.git(self.root, "worktree", "add", "-q", self.tree, self.branch)
        for name, text in self.on_branch.items():
            self.write(self.tree, name, text)
        rs.git(self.tree, "add", "docs-parts")
        rs.git(self.tree, "commit", "-q", "-m", "the parts")
        rs.git(self.root, "worktree", "remove", self.tree)
        rs.git(self.root, "push", "-q", "origin", self.branch)
        self.head = rs.git(self.root, "rev-parse", self.branch)

    def merge(self):
        return goalpush.merge_open(self.root, self.goal, lc.T1, lc.REPO, self.head, when=self.when)

    def show(self, commit, name):
        return rs.git(self.bare, "show", f"{commit}:{name}")


class TakenNumberTests(Case):
    def test_the_own_part_gets_the_next_free_number_and_the_merge_is_pushed(self):
        self.assertEqual(self.merge(), "pushed")
        new = self.github.head()
        self.assertEqual(self.order, ["tool", "tool", "check passed", "push"])
        self.assertEqual(self.show(new, OWN), part("mine", 214).rstrip("\n"))

        rs.git(self.bare, "merge-base", "--is-ancestor", self.main, new)  # raises when main is not held
        clone = self.root.parent / "checked"
        rs.git(self.root.parent, "clone", "-q", "-b", self.branch, str(self.bare), str(clone))
        self.assertEqual(rs.git(clone, "rev-parse", "HEAD"), new)
        result = goaldocs.check(clone)
        self.assertEqual(result.code, 0, result.lines)

    def test_no_other_known_limits_part_is_changed(self):
        self.assertEqual(self.merge(), "pushed")
        changed = rs.git(self.bare, "diff", "--name-only", self.head, self.github.head(), "--", "docs-parts/known-limits")
        self.assertEqual(changed.split(), [OWN])
        self.assertEqual(self.show(self.github.head(), OTHER), part("another", 213).rstrip("\n"))


class TakenOnMainOnlyTests(Case):
    """A task branch whose merge tool does not renumber, so only origin/main holds the other part with the number."""
    on_branch = {OWN: part("mine", 213)}
    theirs = {OTHER: part("another", 213), "docs-parts/status-log/G-0000-T-09.md": STATUS}

    def write(self, top, name, text):
        if name == "tools/merge_main.py":
            line = "renumbered = renumber_clashes(git, root)"
            self.assertIn(line, text)
            text = text.replace(line, "renumbered = []")
        super().write(top, name, text)

    def test_a_number_taken_on_main_is_given_up(self):
        self.assertEqual(self.merge(), "pushed")
        new = self.github.head()
        self.assertEqual(self.show(new, OWN), part("mine", 214).rstrip("\n"))
        self.assertEqual(self.show(new, OTHER), part("another", 213).rstrip("\n"))


class NoClashTests(Case):
    on_branch = {OWN: part("mine", 213)}
    theirs = BAD

    def test_a_failed_merge_is_still_merge_failed_and_the_branch_stays(self):
        self.assertEqual(self.merge(), "merge_failed")
        self.assertEqual(self.order, ["tool"])
        self.assert_unmoved()


class FailsAgainTests(Case):
    theirs = BAD

    def test_nothing_is_pushed_and_the_branch_is_back_at_its_old_head(self):
        self.assertEqual(self.merge(), "merge_failed")
        self.assertEqual(self.order, ["tool", "tool"])
        self.assert_unmoved()
        self.assertIn("limits part renumbering starts", self.entry_words())
        self.assertEqual(rs.git(self.root, "worktree", "list").count(self.tree), 1)
        self.assertEqual(rs.git(self.tree, "rev-parse", "HEAD"), self.head)
        self.assertEqual(rs.git(self.tree, "status", "--porcelain", "--untracked-files=all"), "")


if __name__ == "__main__":
    unittest.main()
