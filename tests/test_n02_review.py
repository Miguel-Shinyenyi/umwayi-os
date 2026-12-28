"""n02 (guide review notes of G-0417, notes 3 and 4): the merge step and a pull request that moved or closed while GitHub was read through the 5 s batch.

1. The merge step reads the head from GitHub again right before it merges (`gh pr view`, never the batch), and the merge command names the
   judged head (`--match-head-commit`). A head that moved inside the 5 s of the batch makes the step refuse with `head_moved`.
2. GitHub cannot be asked by the batch: `live_pulls` keeps the pull request (fail open), and the merge step refuses a CLOSED one with the word
   `closed` before any judge. When the step cannot read the pull request either, it refuses with `unreadable` and asks no judge.
Fakes only: no network, no helper."""
import inspect
import json
import unittest
from unittest import mock

from deploy import driver, ghbatch, panelstep, shadow
from tests import test_g0717x_merge_path as base
from umwayi import goalloop, panel

HEAD = base.HEAD
MOVED = "d" * 40


class Router:
    """A stand-in for `subprocess.run` inside `panelstep`: answers `gh pr view ... headRefOid` with the head of the moment and records `gh pr merge`."""

    def __init__(self, heads):
        self.heads, self.calls = list(heads), []

    def __call__(self, argv, **kw):
        self.calls.append(list(argv))
        out = ""
        if argv[:3] == ["gh", "pr", "view"]:
            out = (self.heads.pop(0) if len(self.heads) > 1 else self.heads[0]) + "\n"
        return mock.Mock(returncode=0, stdout=out, stderr="")

    def merges(self):
        return [c for c in self.calls if c[:3] == ["gh", "pr", "merge"]]

    def views(self):
        return [c for c in self.calls if c[:3] == ["gh", "pr", "view"]]


FACTS = {"paths": ["docs/a.md"], "merged": False, "mergeable": True, "ci_green": True}


def finish(router, root="/nowhere", out=lambda line: None):
    """The real `panelstep.finish` with its real head reader and merge command; fakes only for the facts and the git helpers."""
    with mock.patch.object(panelstep.subprocess, "run", router), mock.patch.object(panelstep, "behind_main", return_value=False), \
            mock.patch.object(panelstep, "limit_number_taken", return_value=False), mock.patch.object(panelstep, "shadow_backup", return_value=True), \
            mock.patch.object(panelstep, "_consume_owner_rows"), mock.patch.object(panelstep.kill, "stopped", return_value=False):
        return panelstep.finish(root, 7, HEAD, gh=lambda r, n: dict(FACTS), out=out)


class HeadReadAgain(unittest.TestCase):
    def test_the_head_is_read_from_github_right_before_the_merge_and_the_merge_names_it(self):
        router = Router([HEAD])
        self.assertEqual(finish(router), ("merged", "agree"))
        self.assertEqual(len(router.views()), 1)  # one fresh read of the head, by `gh pr view`
        self.assertEqual(router.merges(), [["gh", "pr", "merge", "7", "--merge", "--match-head-commit", HEAD]])
        self.assertLess(router.calls.index(router.views()[0]), router.calls.index(router.merges()[0]))  # the read comes before the merge

    def test_a_head_that_moved_after_the_list_makes_the_step_refuse_and_nothing_is_merged(self):
        router = Router([MOVED])
        self.assertEqual(finish(router), ("not_merged", "head_moved"))
        self.assertEqual(router.merges(), [])

    def test_the_batch_holds_no_head_and_the_step_never_reads_the_batch(self):
        self.assertNotIn("headRefOid", ghbatch.FIELDS)  # the cached list cannot say a head
        self.assertNotIn("ghbatch", inspect.getsource(panelstep))
        self.assertNotIn("pr_batch", inspect.getsource(panelstep))


class DriverHeadMoved(unittest.TestCase):
    setUp, plant_vote, make = base.Watcher.setUp, base.Watcher.plant_vote, base.Watcher.make
    """The driver judged HEAD (its own read of the pass); GitHub says MOVED when the merge step looks again."""

    def test_a_window_that_ended_on_a_head_that_moved_since_is_refused_and_not_merged(self):
        (self.home / driver.SHADOW_FILE).write_text(json.dumps(panel.shadow_row(7, "docs", "merge", True)) + "\n", encoding="utf-8")
        (self.home / driver.MERGE_WAITS).write_text(json.dumps({"7": {"head": HEAD, "at": self.clock - 1}}), encoding="utf-8")
        d = self.make()
        d.stop_asked = lambda: False
        router = Router([MOVED])

        def finish_step(root, number, head, **kw):
            return finish(router, root=root, out=kw["out"])

        self.assertEqual(self.head, HEAD)  # the driver's own read still says the judged head
        d.merge_judged(finish=finish_step, merge=lambda *a, **kw: self.fail("a vote was asked again"))
        self.assertEqual(router.merges(), [])  # the merge command never ran
        self.assertTrue([x for x in self.said if "was not merged (head_moved)" in x], self.said)


class ClosedWhenGithubIsUnreadable(unittest.TestCase):
    plant_vote, make = base.Watcher.plant_vote, base.Watcher.make
    def real_merge(self, facts, head, asked):
        def merge(root, number, builder, names, goal, task, **kw):
            kw.pop("run", None)
            return panelstep.merge(root, number, builder, names, goal, task, gh=lambda r, n: facts, head_of=lambda r, n: head,
                                   run=lambda *a: asked.append(a) or "", do_merge=lambda *a: self.fail("merged"), **kw)
        return merge

    def setUp(self):
        base.Watcher.setUp(self)
        (self.home / driver.SHADOW_FILE).write_text(json.dumps(panel.shadow_row(7, "docs", "merge", True)) + "\n", encoding="utf-8")
        failing = ghbatch.PrBatch(clock=lambda: self.clock, run=lambda argv, cwd: (1, ""))  # `gh pr list` and `gh pr view` both fail
        self.make_driver = lambda: (lambda d: (d.__dict__.__setitem__("_pr_batch", failing), d)[1])(self.make())

    def test_the_batch_fails_open_and_keeps_the_pull_request(self):
        d = self.make_driver()
        state = base.rootstate.read(None, None)
        self.assertEqual(list(d.live_pulls(state).values()), [7])  # GitHub could not be asked: nothing dropped

    def test_a_closed_pull_request_that_the_batch_could_not_see_is_refused_with_the_closed_word_and_no_judge_is_asked(self):
        d, asked = self.make_driver(), []
        d.stop_asked = lambda: False
        d.merge_judged(merge=self.real_merge(dict(base.READY, state="CLOSED", paths=["docs/a.md"]), HEAD, asked), running=lambda r, n: False)
        self.assertEqual(asked, [])
        self.assertTrue([x for x in self.said if "Panel: pull request #7 was not merged (closed)." in x], self.said)

    def test_when_the_step_cannot_read_the_pull_request_either_it_says_unreadable_and_asks_no_judge(self):
        d, asked = self.make_driver(), []
        d.stop_asked = lambda: False
        d.merge_judged(merge=self.real_merge(None, None, asked), running=lambda r, n: False)
        self.assertEqual(asked, [])
        self.assertTrue([x for x in self.said if "was not merged (unreadable)" in x], self.said)


if __name__ == "__main__":
    unittest.main()
