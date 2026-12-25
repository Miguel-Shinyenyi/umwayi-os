"""G-0564: the cross goal file guard (umwayi/goalfiles.py), the window of a goal (umwayi/goalwindow.py), the combined goal
fix of MAX_WAITING, and the loop name in the task start line. Fakes only: no network, no Modal."""

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal import test_goal_loop_all as ta
from umwayi import goalcombine, goalfiles, goalloop, goalwindow
from umwayi import goalstate as gs

REPO = Path(__file__).resolve().parents[1]


class SharedFileTests(unittest.TestCase):
    def test_the_generated_list_is_the_one_of_the_repo(self):
        listed = [e["path"] for e in json.loads((REPO / "tools" / "generated_files.json").read_text(encoding="utf-8"))["files"]]
        self.assertEqual(list(goalfiles.GENERATED), listed)

    def test_status_parts_generated_files_and_lock_files_are_shared_by_right(self):
        for path in ("docs-parts/status-log/G-0564-T-01.md", "docs/status-log.md", "tools/ci_map.json", "ui/package-lock.json",
                     "queue.md"):
            self.assertTrue(goalfiles.shared(path), path)
        for path in ("umwayi/goalloop.py", "tests/test_x.py", "docs/goals.md"):
            self.assertFalse(goalfiles.shared(path), path)

    def test_counted_drops_shared_files_and_keeps_none(self):
        self.assertEqual(goalfiles.counted({"umwayi/a.py", "tools/ci_map.json"}), {"umwayi/a.py"})
        self.assertIsNone(goalfiles.counted(None))

    def test_a_folder_entry_covers_what_is_under_it(self):
        self.assertEqual(goalfiles.overlap(["umwayi/a.py", "docs/x.md"], {"umwayi/"}), ["umwayi/a.py"])
        self.assertEqual(goalfiles.overlap(["docs/x.md"], {"umwayi/a.py"}), [])


class ConflictTests(unittest.TestCase):
    def plans(self, table):
        return mock.patch.object(goalfiles.gr, "plan_files", lambda root, g, t: table.get((g, t)))

    def test_an_overlap_names_the_other_task_and_at_most_three_files(self):
        table = {("G-0002", "T-01"): {"a/1", "a/2", "a/3", "a/4", "tools/ci_map.json"}, ("G-0001", "T-01"): {"a/1", "a/2", "a/3", "a/4", "tools/ci_map.json"}}
        busy = [(f, "G-0001", "T-01") for f in sorted(table[("G-0001", "T-01")])]
        with self.plans(table):
            hit = goalfiles.conflict("root", "G-0002", "T-01", busy)
        self.assertEqual(hit, ("G-0001", "T-01", ["a/1", "a/2", "a/3"]))
        # G-0672o (Q-1325): the line now ends with the rule, on purpose; the start of the line is the old pinned text
        self.assertEqual(goalfiles.skip_line("G-0002", "T-01", *hit),
                         "Loop: goal G-0002 task T-01 waits: its files overlap goal G-0001 task T-01 (a/1, a/2, a/3); "
                         "rule: goals that share files build one after the other, the one already building first")

    def test_only_shared_files_in_common_is_no_overlap(self):
        table = {("G-0002", "T-01"): {"x.py", "tools/ci_map.json"}}
        with self.plans(table):
            self.assertIsNone(goalfiles.conflict("root", "G-0002", "T-01", [("tools/ci_map.json", "G-0001", "T-01")]))

    def test_an_unreadable_plan_is_no_overlap_here(self):
        with self.plans({}):
            self.assertIsNone(goalfiles.conflict("root", "G-0002", "T-01", [("x.py", "G-0001", "T-01")]))


class GoalLoopCase(ta.AllCase):
    def setUp(self):
        super().setUp()
        self.open_prs = [7]
        self.made = 0

    def disjoint(self, tasks=1):
        """A goal whose plan files are its own (a committed folder), as the loop tests that pin other limits use."""
        self.made += 1
        folder = f"umwayi/zone{self.made}"
        (self.root / folder).mkdir(parents=True, exist_ok=True)
        (self.root / folder / "notes.md").write_text("notes\n", encoding="utf-8")
        rs.git(self.root, "add", folder)
        rs.git(self.root, "commit", "-q", "-m", f"zone {self.made}")
        goal = self.g_start(tasks, 40, folder)
        self.assertEqual(self.g_approve(goal, goal_budget_uu=200), 0, self.err)
        return goal

    def lines(self, word):
        return [line for line in self.out if word in line]


class CrossGoalTests(GoalLoopCase):
    def test_a_goal_whose_files_overlap_a_finished_task_of_another_goal_waits_and_one_line_says_so_once(self):
        first, second = self.g_ready(1), self.g_ready(1)  # the same plan files
        self.to_review(first, "T-01")
        self.assertEqual(self.loop_all(passes=3), 0, self.err)
        self.assertEqual(self.started, [])
        waits = self.lines("waits: its files overlap")
        self.assertEqual(len(waits), 1, waits)
        self.assertTrue(waits[0].startswith(f"Loop: goal {second} task T-01 waits: its files overlap goal {first} task T-01 ("), waits)
        self.assertIn("umwayi/piece1.py", waits[0])

    def test_goals_with_files_of_their_own_start_side_by_side(self):
        first, second = self.disjoint(), self.disjoint()
        self.to_review(first, "T-01")
        self.assertEqual(self.loop_all(passes=1), 0, self.err)
        self.assertEqual(self.started, [(second, "T-01")])
        self.assertEqual(self.lines("waits: its files overlap"), [])

    def test_the_wait_ends_when_the_other_task_is_merged(self):
        first, second = self.g_ready(1), self.g_ready(1)
        self.to_review(first, "T-01")
        self.on_nap = lambda n: self.merge_next.append((first, "T-01"))
        self.assertEqual(self.loop_all(passes=3), 0, self.err)
        self.assertEqual(self.started, [(second, "T-01")])

    def test_a_goal_with_a_blocked_candidate_does_not_stop_a_later_goal_with_free_files(self):
        first, second, third = self.g_ready(1), self.g_ready(1), self.disjoint()
        self.to_review(first, "T-01")
        self.assertEqual(self.loop_all(passes=1), 0, self.err)
        self.assertEqual(self.started, [(third, "T-01")])


class CombinedGoalTests(GoalLoopCase):
    def combine(self, goal):
        g = gs.read_goal(self.root, goal)
        g[goalcombine.PR_MODE_KEY] = goalcombine.GOAL
        gs.write_goal(self.root, goal, g)

    def test_the_finished_tasks_of_a_combined_goal_do_not_block_its_next_task(self):
        goal = self.disjoint(4)
        self.combine(goal)
        self.to_review(goal, "T-01")
        self.to_review(goal, "T-02")
        self.assertEqual(self.loop(goal, passes=1), 0, self.err)
        self.assertEqual(self.started, [(goal, "T-03")])
        self.assertEqual(self.lines("wait to be published"), [])

    def test_the_same_goal_that_publishes_each_task_stays_held_at_two(self):
        goal = self.disjoint(4)
        self.to_review(goal, "T-01")
        self.to_review(goal, "T-02")
        self.assertEqual(self.loop(goal, passes=1), 0, self.err)
        self.assertEqual(self.started, [])
        self.assertEqual(len(self.lines("wait to be published")), 1)

    def test_combined_tasks_do_not_count_for_the_limit_of_all_goals_together(self):
        combined = self.disjoint(goalloop.MAX_WAITING_ALL + 2)
        self.combine(combined)
        for n in range(1, goalloop.MAX_WAITING_ALL + 2):
            self.to_review(combined, f"T-{n:02d}")
        self.assertEqual(self.loop_all(passes=1), 0, self.err)
        self.assertEqual(self.started, [(combined, f"T-{goalloop.MAX_WAITING_ALL + 2:02d}")])  # held at 5 waiting before the fix

    def test_a_loop_with_a_name_says_it_in_the_start_line(self):
        goal = self.disjoint(1)
        with mock.patch.dict(os.environ, {goalloop.LOOP_ENV: "build-2"}):
            self.assertEqual(self.loop(goal, passes=1), 0, self.err)
        self.assertIn(f"Loop: goal {goal} task T-01 starts next. (loop build-2)", self.out)

    def test_a_loop_without_a_name_or_with_a_bad_one_says_nothing_extra(self):
        for word in (None, "", "Build 2", "build-2; rm", "x" * 40):
            with self.subTest(word=word):
                env = {} if word is None else {goalloop.LOOP_ENV: word}
                self.assertEqual(goalloop._loop_name(env), "")
        self.assertEqual(goalloop._loop_name({goalloop.LOOP_ENV: "plan-1"}), " (loop plan-1)")


class WindowFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        gs.goal_dir(self.root, "G-0001", create=True)  # makes .umwayi, goals and the goal folder
        os.makedirs(self.root / ".umwayi" / "goals" / "G-0001", exist_ok=True)

    def test_it_starts_at_two_halves_to_the_floor_and_grows_to_the_ceiling(self):
        self.assertEqual(goalwindow.limit(self.root, "G-0001"), 2)
        self.assertEqual(goalwindow.note(self.root, "G-0001", "fail"), (2, 1))
        self.assertIsNone(goalwindow.note(self.root, "G-0001", "conflict"))  # at the floor: no change
        self.assertEqual(goalwindow.limit(self.root, "G-0001"), 1)
        seen = []
        for _ in range(5):
            changed = goalwindow.note(self.root, "G-0001", "merge")
            seen.append(changed[1] if changed else None)
        self.assertEqual(seen, [2, 3, 4, None, None])
        self.assertEqual(goalwindow.note(self.root, "G-0001", "conflict"), (4, 2))
        self.assertEqual(goalwindow.note(self.root, "G-0001", "publish"), (2, 3))

    def test_an_unknown_word_changes_nothing(self):
        self.assertIsNone(goalwindow.note(self.root, "G-0001", "hello"))
        self.assertEqual(goalwindow.limit(self.root, "G-0001"), 2)

    def test_one_event_counted_twice_by_two_loops_counts_once(self):
        self.assertEqual(goalwindow.note(self.root, "G-0001", "merge", "merge:T-01"), (2, 3))
        self.assertIsNone(goalwindow.note(self.root, "G-0001", "merge", "merge:T-01"))
        self.assertEqual(goalwindow.limit(self.root, "G-0001"), 3)

    def test_the_file_is_private_and_bounded(self):
        for n in range(40):
            goalwindow.note(self.root, "G-0001", "merge" if n % 2 else "fail", f"k{n}")
        path = self.root / ".umwayi" / "goals" / "G-0001" / goalwindow.NAME
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertLessEqual(path.stat().st_size, goalwindow.MAX_BYTES)
        self.assertLessEqual(len(json.loads(path.read_text(encoding="utf-8"))["keys"]), goalwindow.MAX_KEYS)

    def test_a_bad_file_reads_as_the_start_value(self):
        path = self.root / ".umwayi" / "goals" / "G-0001" / goalwindow.NAME
        for data in (b"not json", b'{"window": 9}', b'{"window": true}', b"[]", b"x" * 5000, b'{"window": 3, "keys": [1]}'):
            with self.subTest(data=data[:20]):
                path.write_bytes(data)
                self.assertEqual(goalwindow.limit(self.root, "G-0001"), 3 if b'"window": 3' in data else 2)
        path.unlink()
        path.symlink_to(self.root / "elsewhere")
        self.assertEqual(goalwindow.limit(self.root, "G-0001"), 2)


class WindowWireTests(unittest.TestCase):
    def ctx(self):
        said = []
        return SimpleNamespace(root="root", say=said.append), said

    def test_the_start_block_is_the_window_when_enough_tasks_of_the_goal_run(self):
        ctx, _ = self.ctx()
        st = goalloop._State()
        with mock.patch.object(goalloop, "_running_count", return_value=2), \
                mock.patch.object(goalloop.goalwindow, "limit", return_value=2):
            self.assertEqual(goalloop._start_block(ctx, st, "G-0001", "T-02", []), "window")
        with mock.patch.object(goalloop, "_running_count", return_value=1), \
                mock.patch.object(goalloop.goalwindow, "limit", return_value=2):
            self.assertIsNone(goalloop._start_block(ctx, st, "G-0001", "T-02", []))
        with mock.patch.object(goalloop, "_running_count", return_value=1), \
                mock.patch.object(goalloop.goalwindow, "limit", return_value=1):
            self.assertEqual(goalloop._start_block(ctx, st, "G-0001", "T-02", []), "window")

    def view(self, states):
        tasks = {t: SimpleNamespace(state=s, seq=1) for t, s in states.items()}
        return {"G-0001": SimpleNamespace(tasks=tasks, stopped=None)}

    def test_a_failure_halves_and_a_merge_grows_the_window_and_each_change_is_said_once(self):
        ctx, said = self.ctx()
        st = goalloop._State()
        calls = []
        notes = {"fail": (2, 1), "merge": (1, 2)}
        with mock.patch.object(goalloop.goalwindow, "note", lambda root, goal, word, key=None: (calls.append((goal, word, key)), notes[word])[1]), \
                mock.patch.object(goalloop.gs, "read_goal", return_value={}):
            for states in ({"T-01": "running", "T-02": "in review"}, {"T-01": "failed", "T-02": "merged"}):
                with mock.patch.object(goalloop.gs, "view", return_value=self.view(states)):
                    goalloop._window_events(ctx, st)
        self.assertEqual(calls, [("G-0001", "fail", "fail:T-01:1"), ("G-0001", "merge", "merge:T-02")])
        self.assertEqual(said, ["Goal G-0001 window 1 (fail)", "Goal G-0001 window 2 (merge)"])

    def test_the_first_look_counts_nothing(self):
        ctx, said = self.ctx()
        st = goalloop._State()
        with mock.patch.object(goalloop.goalwindow, "note") as note, \
                mock.patch.object(goalloop.gs, "view", return_value=self.view({"T-01": "merged"})):
            goalloop._window_events(ctx, st)
        note.assert_not_called()
        self.assertEqual(said, [])


if __name__ == "__main__":
    unittest.main()
