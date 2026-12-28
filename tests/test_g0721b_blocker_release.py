"""G-0721b (owner order 2026-12-28, e2e 48): ready work is picked up once its blocker ends. Fakes only: no network, no helper.

1. A merge by the panel records the task as merged at once, so its files are free (the old code waited for a slice start or a loop pass).
2. The driver's end hold and the loop's pick count fix tries with ONE test (`goalfix.fix_try_ready`).
3. The driver's end ask uses the measured floor of the loop's runs, capped by the slice length.
4. `hold_drain` holds only while a fix try is ready and more than the floor is left.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, rootstate
from tests import test_g0702f_driver_budget as budget_base
from tests import test_g0717x_merge_path as base
from umwayi import gapfeed, goalfix, goalloop, panel

STATE = rootstate.RootState


class Merge(unittest.TestCase):
    """The set up of the watcher tests of G-0717x (fake GitHub, fake clock, a planted vote), without their tests."""
    setUp, plant_vote, make = base.Watcher.setUp, base.Watcher.plant_vote, base.Watcher.make

    def test_a_merge_by_the_panel_releases_the_files_at_once(self):  # old code: no release_after_merge, the task stayed in review
        (self.home / driver.SHADOW_FILE).write_text(json.dumps(panel.shadow_row(7, "docs", "merge", True)) + "\n", encoding="utf-8")
        d = self.make()
        asked = []
        d.release_after_merge = lambda number, **kw: asked.append(number)
        d.publish_after_merge = lambda number, publish=None: asked.append(("publish", number))
        d.stop_asked = lambda: False
        self.assertEqual(d.merge_judged(merge=lambda *a, **kw: ("merged", "agree")), 1)
        self.assertEqual(asked, [7, ("publish", 7)])  # the release comes first: the next task needs its files

    def test_nothing_is_released_after_a_refusal(self):
        d = self.make()
        asked = []
        d.release_after_merge = lambda number, **kw: asked.append(number)
        d.stop_asked = lambda: False
        d.merge_judged(merge=lambda *a, **kw: ("not_merged", "not_green_now"))
        self.assertEqual(asked, [])

    def test_the_release_records_the_merge_and_names_the_pull_request_and_the_task(self):
        d = self.make()
        recorded, views = [], [{("G-M0154", "T-01")}, set()]
        d.stop_asked = lambda: False
        freed = d.release_after_merge(7, view=lambda root, n: "c" * 40,
                                      record=lambda root, g, t, sha, out: recorded.append((g, t, sha)) or True,
                                      busy=lambda root, goal: [("f.py", g, t) for g, t in views.pop(0)])
        self.assertEqual(recorded, [("G-0001", "T-01", "c" * 40)])
        self.assertEqual(freed, [("G-M0154", "T-01")])
        self.assertEqual([x for x in self.said if "pull request #7 merged and recorded" in x],
                         ["Loop: pull request #7 merged and recorded; files released from goal G-M0154 task T-01, so goals that waited on them can start"])

    def test_the_release_runs_after_the_slice_end_was_asked(self):  # e2e48: the end ask came 12 s before #590 merged; old code returned 0
        d = self.make()
        recorded, views = [], [{("G-M0154", "T-01")}, set()]
        d.stop_asked = lambda: True
        freed = d.release_after_merge(7, view=lambda root, n: "c" * 40,
                                      record=lambda root, g, t, sha, out: recorded.append((g, t, sha)) or True,
                                      busy=lambda root, goal: [("f.py", g, t) for g, t in views.pop(0)])
        self.assertEqual(recorded, [("G-0001", "T-01", "c" * 40)])
        self.assertEqual(freed, [("G-M0154", "T-01")])

    def test_the_slice_start_record_still_waits_for_no_end_ask(self):
        d = self.make()
        d.stop_asked = lambda: True
        seen = []
        self.assertEqual(d.record_merged(view=lambda root, n: seen.append(n) or "c" * 40, record=lambda *a: True), 0)
        self.assertEqual(seen, [])

    def test_the_release_asks_only_the_merged_pull_request(self):
        self.pulls[("G-0002", "T-01")] = 8
        d = self.make()
        d.stop_asked = lambda: False
        seen = []
        d.release_after_merge(7, view=lambda root, n: seen.append(n) or None, busy=lambda root, goal: [])
        self.assertEqual(seen, [7])

    def test_a_fault_in_the_release_never_ends_the_pass(self):
        d = self.make()

        def boom(*a, **k):
            raise RuntimeError("x")
        self.assertEqual(d.release_after_merge(7, busy=boom), [])


class FixReady(budget_base.Case):
    def count(self, tasks, pulls=None, tries=None, aside=()):
        d = self.make()
        state = STATE(False, 0, (), tasks, (), dict(pulls or {}))
        with mock.patch.object(rootstate, "read", lambda r, day: state), mock.patch.object(gapfeed, "failed_tries", lambda r, g, t: (tries or {}).get(g, 0)), \
                mock.patch.object(goalfix, "read_measure", lambda root: ([], set(aside))):
            return d.fix_ready_count()

    def test_a_stopped_task_is_not_a_fix_try_ready(self):  # old code: counted, the loop takes only failed tasks or queued ones that hold work (G-0725a: not even with a pull request)
        self.assertEqual(self.count({("G-1", "T"): "stopped"}), 0)
        self.assertEqual(self.count({("G-1", "T"): "stopped"}, pulls={("G-1", "T"): 5}), 0)

    def test_a_task_the_loop_set_aside_is_not_counted(self):  # old code: 10 ready, none started
        tasks = {("G-1", "T"): "failed", ("G-2", "T"): "failed"}
        self.assertEqual(self.count(tasks), 2)
        self.assertEqual(self.count(tasks, aside=[("G-2", "T")]), 1)

    def test_a_task_with_all_its_tries_used_is_not_counted(self):
        self.assertEqual(self.count({("G-1", "T"): "failed"}, tries={"G-1": goalfix.MAX_TRIES}), 0)

    def test_the_driver_and_the_loop_call_the_one_test(self):
        import inspect
        self.assertIn("goalfix.fix_try_ready", inspect.getsource(driver.Driver.fix_ready_count))
        self.assertIn("goalfix.fix_try_ready", inspect.getsource(goalloop._ready_fix_tries))

    def test_the_predicate(self):
        self.assertTrue(goalfix.fix_try_ready("failed", False, 0))
        self.assertTrue(goalfix.fix_try_ready("stopped", True, 2))
        self.assertFalse(goalfix.fix_try_ready("stopped", False, 0))
        self.assertFalse(goalfix.fix_try_ready("failed", False, goalfix.MAX_TRIES))
        self.assertFalse(goalfix.fix_try_ready("failed", False, 0, skipped=True))


class Floor(budget_base.Case):
    def plant(self, d, runs, skip=()):
        goalfix.write_measure(d.root, runs, skip)

    def test_the_end_floor_is_flat_with_no_measure(self):
        d = self.make()
        self.assertEqual(d.end_floor(), driver.BUILD_MIN_S)

    def test_a_slow_slice_raises_the_end_floor_to_the_upper_quartile_of_its_runs(self):  # old code: 420 s flat, a 448 s build was cut
        d = self.make()
        d.slice_s = 2460
        self.plant(d, [300, 400, 448, 450])
        self.assertEqual(d.end_floor(), 450)

    def test_the_end_floor_is_capped_below_the_slice_length(self):
        d = self.make()
        d.slice_s = 1000
        self.plant(d, [2000, 2100, 2200])
        self.assertEqual(d.end_floor(), 1000 - goalfix.END_MARGIN_S)

    def test_two_runs_are_no_measure(self):
        d = self.make()
        self.plant(d, [900, 900])
        self.assertEqual(d.end_floor(), driver.BUILD_MIN_S)

    def test_the_loop_fix_floor_is_the_same_number(self):
        with mock.patch.object(goalloop, "_RUNS", [300, 400, 448, 450]), mock.patch.object(goalloop, "_BEGUN", [2000, 0.0]):
            self.assertEqual(goalloop.fix_floor(), 450)
        with mock.patch.object(goalloop, "_RUNS", [300, 400, 448, 900]), mock.patch.object(goalloop, "_BEGUN", [600, 0.0]):
            self.assertEqual(goalloop.fix_floor(), 600 - goalfix.END_MARGIN_S)
        with mock.patch.object(goalloop, "_RUNS", []):
            self.assertEqual(goalloop.fix_floor(), goalloop.MIN_BUILD_START_S)

    def test_the_loop_writes_the_measure_the_driver_reads(self):
        d = self.make()
        st = goalloop._State()
        st.held.add(("retry", "G-1", "T-01", 0))
        st.nostart.add(("G-2", "T-01"))
        ctx = mock.Mock(root=d.root)
        with mock.patch.object(goalloop, "_RUNS", [10, 20, 30]):
            goalloop._publish_measure(ctx, st)
        self.assertEqual(goalfix.read_measure(d.root), ([10, 20, 30], {("G-1", "T-01"), ("G-2", "T-01")}))

    def test_a_missing_or_bad_measure_reads_empty(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(goalfix.read_measure(root), ([], set()))
            (Path(root) / ".umwayi").mkdir()
            (Path(root) / goalfix.MEASURE_FILE).write_text("{", encoding="utf-8")
            self.assertEqual(goalfix.read_measure(root), ([], set()))

    def test_a_small_cap_never_lowers_the_flat_floor(self):  # CI of PR 591: a loop that began with 300 s left started a fix try (floor fell to 240)
        self.assertEqual(goalfix.end_floor(420, [], 240), 420)
        self.assertEqual(goalfix.end_floor(420, [700, 720, 740], 240), 420)
        self.assertEqual(goalfix.end_floor(420, [700, 720, 740], 600), 600)


class HoldDrain(budget_base.Case):
    """`hold_drain` had no direct test (G-0702f tested it through `once`)."""

    def hold(self, ready, left, runs=()):
        d = self.make()
        d.slice_s = 2460
        if runs:
            goalfix.write_measure(d.root, runs, ())
        d.mono = lambda: 1000.0
        with mock.patch.object(d, "fix_ready_count", lambda: ready):
            return d, d.hold_drain(1000.0 + left)

    def test_held_while_a_fix_try_is_ready_and_more_than_the_floor_is_left(self):
        d, held = self.hold(3, driver.BUILD_MIN_S + 30)
        self.assertTrue(held)
        self.assertEqual([x for x in self.out if x.startswith("Loop: slice end held: 3 fix try(s) ready")],
                         [f"Loop: slice end held: 3 fix try(s) ready, {driver.BUILD_MIN_S + 30} s left; the end is asked {driver.BUILD_MIN_S} s before the loop deadline "
                          f"(a build needs {driver.BUILD_MIN_S} s)"])

    def test_not_held_with_no_fix_try_ready(self):
        self.assertFalse(self.hold(0, 2000)[1])

    def test_not_held_at_or_below_the_floor(self):
        self.assertFalse(self.hold(3, driver.BUILD_MIN_S)[1])

    def test_a_slow_slice_ends_the_hold_earlier(self):  # old code: held at 470 s left, the loop then started no build of 450 s
        self.assertTrue(self.hold(3, 470)[1])
        self.assertFalse(self.hold(3, 470, runs=[400, 448, 500])[1])


if __name__ == "__main__":
    unittest.main()
