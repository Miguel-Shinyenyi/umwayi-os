"""A known-limits number that main already has is a conflict with main, though git sees none.

Seen live on 2026-12-14, five times in one day: two pull requests each took the next free number on their own branch
(404 and 405 took 422; 407, 410 and 411 took 425). Each wrote its own file, GitHub said MERGEABLE, each was green alone,
and after both were merged the docs build of main was refused and every open pull request turned red.

The set up is the one of tests/test_goalpush_limit_number.py: git, the merge tool and the docs build are real, `origin`
is a local bare repo and GitHub is faked. Nothing uses the network.
"""

import unittest
from unittest import mock

from deploy import panelstep
from tests.goal import runsupport as rs
from tests.test_goalpush_limit_number import OTHER, OWN, STATUS, Case, part
from umwayi import goalpush


class MainTookTheNumber(Case):
    """The task's part has 213 and, after the task was published, main got another part with 213."""
    on_branch = {OWN: part("mine", 213)}
    theirs = {OTHER: part("another", 213), "docs-parts/status-log/G-0000-T-09.md": STATUS}

    def setUp(self):
        super().setUp()
        self.github.mergeable = "MERGEABLE"  # each side wrote its own file: git and GitHub see no conflict

    def fetch(self):
        rs.git(self.root, "fetch", "-q", "origin")


class ReadTests(MainTookTheNumber):
    def test_the_parts_a_pull_request_adds_are_found_and_the_clash_is_seen_once_main_is_known(self):
        self.assertEqual(goalpush.limits_parts_of(self.root, self.head), [OWN])
        self.assertFalse(goalpush.limit_number_clash(self.root, self.head, [OWN]))  # the local origin/main is still old
        self.fetch()
        self.assertEqual(goalpush.limits_parts_of(self.root, self.head), [OWN])
        self.assertTrue(goalpush.limit_number_clash(self.root, self.head, [OWN]))
        self.assertTrue(panelstep.limit_number_taken(self.root, self.head, ["umwayi/x.py", OWN]))

    def test_no_clash_is_said_on_any_doubt(self):
        self.fetch()
        for ref, paths in ((self.head, []), (self.head, None), (self.head, ["umwayi/x.py", "docs/KNOWN-LIMITS.md"]),
                           (self.head, ["docs-parts/known-limits/not-there.md"]),
                           (self.head, ["docs-parts/known-limits/../../x.md", 7]),
                           ("a" * 40, [OWN]), ("main", [OWN]), (None, [OWN])):
            with self.subTest(ref=ref, paths=paths):
                self.assertFalse(goalpush.limit_number_clash(self.root, ref, paths))
        self.assertEqual(goalpush.limits_parts_of(self.root, "main"), [])
        self.assertEqual(goalpush.limits_parts_of(self.root, "a" * 40), [])
        with mock.patch.object(goalpush, "limit_number_clash", side_effect=OSError("git")):
            self.assertFalse(panelstep.limit_number_taken(self.root, self.head, [OWN]))

    def test_the_part_of_main_itself_is_not_a_clash_with_itself(self):
        self.fetch()
        main = rs.git(self.root, "rev-parse", "refs/remotes/origin/main")
        self.assertEqual(goalpush.limits_parts_of(self.root, main), [])
        self.assertFalse(goalpush.limit_number_clash(self.root, main, [OTHER]))


class AnotherNumberTests(MainTookTheNumber):
    theirs = {OTHER: part("another", 214) + "\nnumber: 213\n", "docs-parts/status-log/G-0000-T-09.md": STATUS}

    def test_only_the_header_takes_a_number(self):
        self.fetch()
        self.assertFalse(goalpush.limit_number_clash(self.root, self.head, [OWN]))  # 213 is in the body of the other part


class LoopTests(MainTookTheNumber):
    def test_the_loop_merges_main_into_it_and_the_part_gets_the_next_free_number(self):
        self.fetch()
        self.loop()
        new = self.github.head()
        self.assertNotEqual(new, self.head, self.out)
        self.assertEqual(self.show(new, OWN), part("mine", 214).rstrip("\n"))
        self.assertEqual(self.show(new, OTHER), part("another", 213).rstrip("\n"))
        rs.git(self.bare, "merge-base", "--is-ancestor", self.main, new)  # raises when main is not held
        self.assertTrue(any("has a number that main also has" in line for line in self.out), self.out)
        self.assertFalse(goalpush.limit_number_clash(self.root, new, goalpush.limits_parts_of(self.root, new)))

    def test_a_pull_request_with_no_clash_is_left_alone_as_before(self):
        self.loop()  # the local origin/main is old, so no clash is known: GitHub said mergeable and nothing is done
        self.assertEqual(self.github.head(), self.head)


class PanelTests(unittest.TestCase):
    FACTS = {"paths": ["umwayi/x.py", OWN], "merged": False, "mergeable": True, "ci_green": True, "diff": "+x\n",
             "head": "a" * 40}

    def test_the_merge_step_refuses_before_any_judge_runs(self):
        def boom(*a, **k):
            raise AssertionError("a judge ran")

        said = []
        with mock.patch.object(panelstep.kill, "stopped", return_value=False), \
                mock.patch.object(panelstep.kill, "state", return_value=None), \
                mock.patch.object(panelstep, "limit_number_taken", return_value=True) as taken:
            got = panelstep.merge("/nowhere", 7, "b", ["a", "b", "c"], "G-0001", "T-01", run=boom,
                                  gh=lambda root, number: dict(self.FACTS), head_of=lambda root, number: "a" * 40,
                                  do_merge=boom, out=said.append)
        self.assertEqual(got, (panelstep.REFUSED, panelstep.NUMBER_TAKEN))
        self.assertEqual(taken.call_args.args, ("/nowhere", "a" * 40, self.FACTS["paths"]))
        self.assertIn("Panel: pull request #7 was not merged (limit_number_taken).", said)

    def test_the_finish_after_the_veto_window_refuses_too(self):
        def boom(*a, **k):
            raise AssertionError("a merge ran")

        said = []
        with mock.patch.object(panelstep.kill, "stopped", return_value=False), \
                mock.patch.object(panelstep.kill, "state", return_value=None), \
                mock.patch.object(panelstep, "limit_number_taken", return_value=True):
            got = panelstep.finish("/nowhere", 7, "a" * 40, gh=lambda root, number: dict(self.FACTS),
                                   head_of=lambda root, number: "a" * 40, do_merge=boom, out=said.append)
        self.assertEqual(got, (panelstep.REFUSED, panelstep.NUMBER_TAKEN))


if __name__ == "__main__":
    unittest.main()
