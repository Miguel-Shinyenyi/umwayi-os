"""G-0721a (owner order 2026-12-28, e2e 48): the merge of an accepted green pull request runs when its veto window ends, and the next waiting
ready task is published right after a merge. Fakes only: no network, no helper.

1. The watcher finds a pull request again when its veto window has ended (the same head was told before the window began).
2. The review lane ends its queue step once for each ended window (`merge_due`), so the merge is the next step.
3. A pull request that is already merged is a note, not `was not merged (already_merged)`.
4. After a merge by the panel the oldest ready task is published at once (`goalloop.publish_next`), one pull request only.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, panelstep
from tests import test_g0717x_merge_path as base
from umwayi import goal as gl, goalloop, mergewatch, panel

HEAD = base.HEAD


class Fixture(unittest.TestCase):
    """The set up of the watcher tests of G-0717x (fake GitHub, fake clock, a planted vote), without their tests."""
    setUp, plant_vote, make = base.Watcher.setUp, base.Watcher.plant_vote, base.Watcher.make

    def window(self, at):
        (self.home / driver.MERGE_WAITS).write_text(json.dumps({"7": {"head": HEAD, "at": at}}), encoding="utf-8")


class WindowEnded(Fixture):
    def test_a_window_that_has_ended_is_told_again_at_the_same_head(self):  # old code: told once for the head, then silent for ever
        d = self.make()
        d.merge_watch()  # before the window: told, the merge step opens the window
        mergewatch.take(self.home)
        self.window(self.clock + 180)
        self.said.clear()
        self.assertEqual(d.merge_watch(), [])  # inside the window: nothing
        self.clock += 200  # the window ended
        self.assertEqual(d.merge_watch(), [{"pr": 7, "head": HEAD}])
        self.assertEqual([e["pr"] for e in mergewatch.read(self.home)], [7])
        self.assertEqual([x for x in self.said if "Merge watcher" in x],
                         [f"Merge watcher: the veto window of pull request #7 ended at head {HEAD}, the merge step runs now"])
        mergewatch.take(self.home)
        d.merge_watch()
        self.assertEqual([e["pr"] for e in mergewatch.read(self.home)], [7])  # H-06: written once more, said no more
        self.assertEqual([x for x in self.said if "Merge watcher" in x][1:], [])
        mergewatch.take(self.home)
        d.merge_watch()
        self.assertEqual(mergewatch.read(self.home), [])  # said once for this window

    def test_the_lane_ends_its_queue_step_once_when_a_window_has_ended(self):  # old code: the merge waited for the next full pass
        d = self.make()
        d._in_review_lane = True
        d._lane_pulls = set()
        d.open_pull_numbers = lambda: set()
        d.own_ci_done = lambda: False
        self.window(self.clock + 180)
        self.assertFalse(d.pull_waits_in_lane())  # inside the window
        self.clock += 181
        self.assertTrue(d.pull_waits_in_lane())  # the window ended: the queue step ends, the merge is next
        self.assertFalse(d.pull_waits_in_lane())  # once
        self.assertFalse(d.merge_due())

    def test_a_window_of_a_pull_request_that_is_not_ours_is_no_reason_to_stop(self):
        d = self.make()
        (self.home / driver.MERGE_WAITS).write_text(json.dumps({"99": {"head": HEAD, "at": 1.0}}), encoding="utf-8")
        self.assertFalse(d.merge_due())


class AlreadyMerged(unittest.TestCase):
    def test_finish_says_a_note_for_a_merged_pull_request(self):  # old code: "was not merged (already_merged)."
        said = []
        with tempfile.TemporaryDirectory() as root:
            result = panelstep.finish(root, 7, HEAD, gh=lambda r, n: {"merged": True}, head_of=lambda r, n: HEAD,
                                      do_merge=lambda r, n, h: True, out=said.append)
        self.assertEqual(result, ("not_merged", "already_merged"))
        self.assertEqual(said, ["Panel: pull request #7 is already merged. Nothing to do."])


class PublishNext(Fixture):
    def test_a_merge_by_the_panel_publishes_the_next_waiting_task_at_once(self):  # old code: nothing publishes until a build fits
        (self.home / driver.SHADOW_FILE).write_text(json.dumps(panel.shadow_row(7, "docs", "merge", True)) + "\n", encoding="utf-8")
        d = self.make()
        asked = []
        d.publish_after_merge = lambda number, publish=None: asked.append(number)
        d.stop_asked = lambda: False
        self.assertEqual(d.merge_judged(merge=lambda *a, **kw: ("merged", "agree")), 1)
        self.assertEqual(asked, [7])

    def test_nothing_is_published_after_a_refusal(self):
        (self.home / driver.SHADOW_FILE).write_text(json.dumps(panel.shadow_row(7, "docs", "merge", True)) + "\n", encoding="utf-8")
        d = self.make()
        asked = []
        d.publish_after_merge = lambda number, publish=None: asked.append(number)
        d.merge_judged(merge=lambda *a, **kw: ("not_merged", "not_green_now"))
        self.assertEqual(asked, [])

    def test_the_publish_fault_never_ends_the_pass(self):
        d = self.make()

        def boom(number):
            raise RuntimeError("x")
        self.assertIsNone(d.publish_after_merge(7, publish=boom))

    def test_publish_next_publishes_the_oldest_task_and_names_both_numbers(self):
        said = []
        with tempfile.TemporaryDirectory() as root:
            ctx = gl.make_ctx(root, out=said.append, err=said.append)
            reads = [[("G-M0170", "T-01"), ("G-M0171", "T-01")], [("G-M0171", "T-01")]]
            with mock.patch.object(goalloop, "_unpublished", side_effect=lambda c: reads.pop(0)), \
                    mock.patch.object(goalloop, "_task_pending", side_effect=lambda c, p: p), \
                    mock.patch.object(goalloop.goalpr, "memo_end"), \
                    mock.patch.object(goalloop, "_publish") as publish:
                self.assertEqual(goalloop.publish_next(ctx, 590), ("G-M0170", "T-01"))
        publish.assert_called_once()
        self.assertEqual(publish.call_args[0][2], True)  # the oldest first, one at a time (`_publish_pick`)
        self.assertEqual(said, ["Publish next: pull request #590 was merged. Goal G-M0170 task T-01, the oldest ready task, is published now."])

    def test_publish_next_says_nothing_when_nothing_waits_or_nothing_went_out(self):
        said = []
        with tempfile.TemporaryDirectory() as root:
            ctx = gl.make_ctx(root, out=said.append, err=said.append)
            with mock.patch.object(goalloop, "_unpublished", return_value=[]), mock.patch.object(goalloop, "_publish") as publish:
                self.assertIsNone(goalloop.publish_next(ctx, 590))
            publish.assert_not_called()
            with mock.patch.object(goalloop, "_unpublished", return_value=[("G-1", "T-01")]), \
                    mock.patch.object(goalloop, "_task_pending", side_effect=lambda c, p: p), \
                    mock.patch.object(goalloop.goalpr, "memo_end"), mock.patch.object(goalloop, "_publish"):
                self.assertIsNone(goalloop.publish_next(ctx, 590))  # the one-open-PR rule held it back
        self.assertEqual(said, [])

    def test_the_kill_switch_holds_it(self):
        with tempfile.TemporaryDirectory() as root:
            ctx = gl.make_ctx(root, out=lambda s: None, err=lambda s: None)
            with mock.patch.object(goalloop.kill, "stopped", return_value=True), mock.patch.object(goalloop, "_unpublished") as un:
                self.assertIsNone(goalloop.publish_next(ctx, 1))
            un.assert_not_called()


if __name__ == "__main__":
    unittest.main()
