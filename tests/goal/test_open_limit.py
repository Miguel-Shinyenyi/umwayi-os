"""Q-0355 (the owner, 2026-12-13): more than one pull request of umwayi may be open, one for a goal, when
`open_pull_requests` in umwayi.json says so. As a merge queue: several entries, each against main, and one that fails
holds back only itself. Without the key the number is 1 and nothing changes."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from umwayi import config, goalci, goalpr
from umwayi.errors import UmwayiError

REPO = "owner/project"


def rows(*pairs):
    return [{"number": n, "headRefName": h} for n, h in pairs]


class RootCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        goalci._TURNS.clear()

    def limit(self, n):
        data = {"memory_dir": "memory", "private_paths": []}
        if n is not None:
            data["open_pull_requests"] = n
        (self.root / "umwayi.json").write_text(json.dumps(data), encoding="utf-8")

    def gh(self, listed):
        answer = (1, b"") if listed is None else (0, json.dumps(listed).encode())
        return mock.patch.multiple(goalpr, _gh=lambda argv: answer), \
            mock.patch.object(goalpr.shutil, "which", lambda name: "/usr/bin/gh")

    def slot(self, listed, goal, own=()):
        a, b = self.gh(listed)
        with a, b:
            return goalpr.slot(self.root, REPO, goal, own)


class ConfigTests(RootCase):
    def test_without_the_key_the_limit_is_one(self):
        self.limit(None)
        self.assertEqual((config.load_config(self.root).open_pull_requests, goalpr.open_limit(self.root)), (1, 1))

    def test_one_to_four_are_taken(self):
        for n in (1, 2, 4):
            self.limit(n)
            self.assertEqual(goalpr.open_limit(self.root), n)

    def test_anything_else_is_a_config_error_and_the_limit_reads_as_one(self):
        for bad in (0, 5, True, "2", 2.0, None.__class__):
            if bad is None.__class__:
                continue
            self.limit(bad)
            with self.assertRaises(UmwayiError):
                config.load_config(self.root)
            self.assertEqual(goalpr.open_limit(self.root), 1)

    def test_a_root_with_no_config_reads_as_one(self):
        self.assertEqual(goalpr.open_limit(self.root), 1)


class HeadTests(unittest.TestCase):
    def test_the_goal_of_a_task_branch_and_of_a_goal_branch(self):
        self.assertEqual(goalpr.goal_of_head("umwayi/g-0179-t-02"), "G-0179")
        self.assertEqual(goalpr.goal_of_head("umwayi/g-0179"), "G-0179")

    def test_any_other_head_names_no_goal(self):
        for head in ("umwayi/other", "fix/g-0179-t-02", "umwayi/g-0179-t-02-x", "", None, 7):
            self.assertIsNone(goalpr.goal_of_head(head), head)


class SlotTests(RootCase):
    def test_with_the_limit_of_one_any_other_open_pull_request_holds_it_back_as_before(self):
        self.limit(None)
        self.assertEqual(self.slot(rows((7, "umwayi/g-0002-t-01")), "G-0001"), (False, 7, "limit"))
        self.assertEqual(self.slot(rows((7, "umwayi/g-0002-t-01")), "G-0002", own=(7,)), (True, None, None))
        self.assertEqual(self.slot([], "G-0001"), (True, None, None))

    def test_with_two_another_goals_pull_request_does_not_hold_it_back(self):
        self.limit(2)
        self.assertEqual(self.slot(rows((7, "umwayi/g-0002-t-01")), "G-0001"), (True, None, None))

    def test_a_pull_request_of_the_same_goal_holds_it_back(self):
        self.limit(2)
        self.assertEqual(self.slot(rows((7, "umwayi/g-0001-t-01")), "G-0001"), (False, 7, "goal"))
        self.assertEqual(self.slot(rows((7, "umwayi/g-0001-t-01")), "G-0001", own=(7,)), (True, None, None))

    def test_a_full_count_holds_it_back(self):
        self.limit(2)
        listed = rows((7, "umwayi/g-0002-t-01"), (9, "umwayi/g-0003-t-01"))
        self.assertEqual(self.slot(listed, "G-0001"), (False, 7, "limit"))

    def test_a_pull_request_from_outside_does_not_count_and_one_with_no_goal_in_its_head_counts_for_every_goal(self):
        self.limit(2)
        self.assertEqual(self.slot(rows((5, "fix/by-hand"), (7, "umwayi/g-0002-t-01")), "G-0001"), (True, None, None))
        self.assertEqual(self.slot([{"number": 8}], "G-0001"), (False, 8, "goal"))

    def test_a_list_that_cannot_be_read_is_none(self):
        for n in (None, 2):
            self.limit(n)
            self.assertEqual(self.slot(None, "G-0001"), (None, None, None))

    def test_the_words_name_the_limit(self):
        self.limit(None)
        self.assertIn("one pull request at a time", goalpr.slot_words(self.root))
        self.limit(3)
        self.assertIn("at most 3 pull requests open, one for a goal", goalpr.slot_words(self.root))


class TurnTests(RootCase):
    MINE = [("G-0001", "T-01", 7, "umwayi/g-0001-t-01"), ("G-0002", "T-01", 9, "umwayi/g-0002-t-01")]

    def test_with_the_limit_of_one_two_open_come_back_as_two_and_the_step_looks_at_none(self):
        self.limit(None)
        self.assertEqual(goalci.one_of(self.root, "ci", list(self.MINE)), self.MINE)

    def test_with_two_each_pass_takes_the_next_one_and_each_step_has_its_own_turn(self):
        self.limit(2)
        got = [goalci.one_of(self.root, "ci", list(self.MINE))[0][2] for _ in range(4)]
        self.assertEqual(got, [7, 9, 7, 9])
        self.assertEqual(goalci.one_of(self.root, "main", list(self.MINE))[0][2], 7)

    def test_one_open_is_that_one_and_more_open_than_the_limit_is_left_as_it_is(self):
        self.limit(2)
        self.assertEqual(goalci.one_of(self.root, "ci", self.MINE[:1]), self.MINE[:1])
        three = self.MINE + [("G-0003", "T-01", 11, "umwayi/g-0003-t-01")]
        self.assertEqual(goalci.one_of(self.root, "ci", three), three)


class StartBlockTests(RootCase):
    def block(self, answers, failed=()):
        ctx = SimpleNamespace(root=self.root)
        with mock.patch.object(goalci, "_published", lambda c: list(TurnTests.MINE)), \
                mock.patch.object(goalci.goalpush, "origin_repo", lambda root: REPO), \
                mock.patch.object(goalci.shutil, "which", lambda name: "/usr/bin/gh"), \
                mock.patch.object(goalci.goalpr, "open_numbers", lambda repo: [7, 9]), \
                mock.patch.object(goalci.goalpr, "merge_answer", lambda repo, n, b: (answers[n], f"head{n}")), \
                mock.patch.object(goalci, "read_runs",
                                  lambda gh, repo, head: [{"conclusion": "failure"}] if head in failed else []):
            return goalci.start_block_of(ctx)

    def test_with_two_open_the_one_that_conflicts_holds_back_its_goal(self):
        self.limit(2)
        got = self.block({7: "mergeable", 9: "conflicting"})
        self.assertEqual(got, ("G-0002", 9, "head9", "conflicts with main"))

    def test_with_two_open_a_failed_run_on_one_holds_back_its_goal(self):
        self.limit(2)
        self.assertEqual(self.block({7: "mergeable", 9: "mergeable"}, failed=("head7",))[:2], ("G-0001", 7))

    def test_two_good_ones_hold_nothing_back(self):
        self.limit(2)
        self.assertIsNone(self.block({7: "mergeable", 9: "mergeable"}))

    def test_with_the_limit_of_one_two_open_hold_nothing_back_as_before(self):
        self.limit(None)
        self.assertIsNone(self.block({7: "conflicting", 9: "conflicting"}))


class MemoTests(RootCase):
    """Q-0376: the read-only steps of one pass use one answer of GitHub; a publish path never does."""

    def counted(self):
        calls = []

        def gh(argv):
            calls.append(argv)
            return 0, json.dumps(rows((7, "umwayi/g-0002-t-01"))).encode()
        return calls, mock.patch.object(goalpr, "_gh", gh), mock.patch.object(goalpr.shutil, "which", lambda n: "/usr/bin/gh")

    def test_outside_a_pass_every_ask_goes_to_github(self):
        calls, a, b = self.counted()
        with a, b:
            goalpr.open_numbers(REPO), goalpr.open_numbers(REPO)
        self.assertEqual(len(calls), 2)

    def test_between_start_and_end_the_first_answer_is_used_again_and_a_copy_is_given(self):
        calls, a, b = self.counted()
        self.addCleanup(goalpr.memo_end)
        with a, b:
            goalpr.memo_start()
            first = goalpr.open_numbers(REPO)
            first.append(99)
            self.assertEqual(goalpr.open_numbers(REPO), [7])
            goalpr.memo_end()
            goalpr.open_numbers(REPO)
        self.assertEqual(len(calls), 2)

    def test_an_answer_that_could_not_be_read_is_not_kept(self):
        self.addCleanup(goalpr.memo_end)
        a, b = self.gh(None)
        with a, b:
            goalpr.memo_start()
            self.assertIsNone(goalpr.open_numbers(REPO))
        a, b = self.gh(rows((7, "umwayi/g-0002-t-01")))
        with a, b:
            self.assertEqual(goalpr.open_numbers(REPO), [7])

    def test_the_slot_of_a_publish_ends_the_memo_and_reads_again(self):
        self.limit(None)
        calls, a, b = self.counted()
        self.addCleanup(goalpr.memo_end)
        with a, b:
            goalpr.memo_start()
            goalpr.open_numbers(REPO)
            self.assertEqual(goalpr.slot(self.root, REPO, "G-0001"), (False, 7, "limit"))
        self.assertEqual(len(calls), 2)
        self.assertIsNone(goalpr._MEMO)


class RepoSettingTests(unittest.TestCase):
    def test_this_repos_own_setting_is_one(self):
        """The owner, 2026-12-14: one pull request at a time, umwayi's and the outside builder's together (it was two
        from 2026-12-13). To change the number, change `umwayi.json` and this line together."""
        from pathlib import Path
        from umwayi import goalpr
        self.assertEqual(goalpr.open_limit(Path(__file__).resolve().parents[2]), 1)


class OutsideTests(RootCase):
    """The owner, 2026-12-14: an open pull request from outside takes a place of the limit when umwayi opens one."""

    def split(self, listed):
        a, b = self.gh(listed)
        with a, b:
            return goalpr.open_split(REPO)

    def slot_with(self, listed, goal, own=(), limit=1):
        self.limit(limit)
        a, b = self.gh(listed)
        with a, b:
            inside, outside = goalpr.open_split(REPO)
            return goalpr.slot(self.root, REPO, goal, own, busy=inside, outside=outside)

    def test_one_answer_is_split_by_the_head_branch(self):
        listed = rows((9, "fix/outside"), (7, "umwayi/g-0001-t-01"), (8, None), (5, "feature"))
        self.assertEqual(self.split(listed), ([7, 8], [5, 9]))
        self.assertEqual(self.split([]), ([], []))

    def test_an_answer_that_cannot_be_read_is_none(self):
        for bad in (None, [{"number": "7"}], [{"number": True, "headRefName": "x"}], {"number": 7}, [7]):
            with self.subTest(bad=bad):
                self.assertIsNone(self.split(bad))

    def test_with_a_limit_of_one_an_outside_pull_request_holds_every_goal_back(self):
        self.assertEqual(self.slot_with(rows((9, "fix/outside")), "G-0001"), (False, 9, "outside"))

    def test_nothing_open_is_free(self):
        self.assertEqual(self.slot_with([], "G-0001"), (True, None, None))

    def test_umwayis_own_open_pull_request_is_named_first(self):
        listed = rows((9, "fix/outside"), (7, "umwayi/g-0002-t-01"))
        self.assertEqual(self.slot_with(listed, "G-0001"), (False, 7, "limit"))

    def test_with_a_limit_of_two_an_outside_one_takes_one_place(self):
        self.assertEqual(self.slot_with(rows((9, "fix/outside")), "G-0001", limit=2), (True, None, None))
        listed = rows((9, "fix/outside"), (7, "umwayi/g-0002-t-01"))
        self.assertEqual(self.slot_with(listed, "G-0001", limit=2), (False, 9, "outside"))
        two = rows((9, "fix/outside"), (10, "fix/other"))
        self.assertEqual(self.slot_with(two, "G-0001", limit=2), (False, 9, "outside"))

    def test_the_slot_without_the_outside_list_is_as_before(self):
        self.limit(1)
        self.assertEqual(self.slot(rows((9, "fix/outside")), "G-0001"), (True, None, None))

    def test_the_repair_steps_still_do_not_see_an_outside_pull_request(self):
        a, b = self.gh(rows((9, "fix/outside"), (7, "umwayi/g-0001-t-01")))
        with a, b:
            self.assertEqual(goalpr.open_numbers(REPO), [7])
            self.assertEqual(goalpr.open_heads(REPO), [(7, "umwayi/g-0001-t-01")])


if __name__ == "__main__":
    unittest.main()
