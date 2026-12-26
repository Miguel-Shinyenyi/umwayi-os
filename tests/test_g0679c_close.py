"""G-0679c: three closes of the e2e 28 review.

RB14 and RC16: the worktree cap is met again after every give back: the start gives back up to RECLAIM_ROUNDS times, then ends as
`worktree_cap`. A worktree_cap hit of a fix try is not a counted try, and says so in one line.
RC12: a builder that ended `helper_denied` is out for HARD_FAULT_S (4 hours), so the next fix try draws another builder.
Fakes only: no git, no network, no subprocess.
"""

import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from umwayi import goal as gl
from umwayi import goalgit as gg
from umwayi import goalrun as gr
from umwayi import limitwindows, needsyou, roleseats


class _Done(Exception):
    pass


class _Run:
    """The few members that `_Run.check_start` uses."""

    def __init__(self):
        self.root, self.goal, self.task = Path("."), "G-0001", "T-01"
        self.said, self.finished = [], []

    def task_or_none(self):
        return self.task

    def park_leftover_branch(self, found):
        return False

    def clear_own_leftover(self, found):  # G-0681a (on purpose): check_start clears the task's own leftover first; this fake has none
        return False

    def say(self, line):
        self.said.append(line)

    def say_sweep(self, n):  # G-0697a: check_start says the sweep line through this member (G-0696a)
        self.said.append(gr.WORKTREE_SWEEP_LINE.format(n=n))

    def finish(self, cause, **kw):
        self.finished.append(cause)
        raise _Done(cause)

    check_start = gr._Run.check_start


CAP = gg.Refused("leftover", [("cap", "eight worktrees")])


class ReclaimRoundsTests(unittest.TestCase):
    def test_the_cap_gives_back_three_times_then_ends_as_worktree_cap(self):
        run = _Run()
        with mock.patch.object(gg, "start_check", side_effect=CAP) as check, \
                mock.patch.object(gr, "reclaim_worktrees", return_value=["a"]) as rec:
            with self.assertRaises(_Done):
                run.check_start()
        self.assertEqual(gr.RECLAIM_ROUNDS, 3)
        self.assertEqual(rec.call_count, 3)
        self.assertEqual(check.call_count, 4)
        self.assertEqual(run.finished, ["worktree_cap"])

    def test_nothing_to_give_back_ends_at_once(self):
        run = _Run()
        with mock.patch.object(gg, "start_check", side_effect=CAP), mock.patch.object(gr, "reclaim_worktrees", return_value=[]) as rec:
            with self.assertRaises(_Done):
                run.check_start()
        self.assertEqual(rec.call_count, 1)
        self.assertEqual(run.finished, ["worktree_cap"])


class _Ctx:
    root = Path(".")

    def __init__(self):
        self.lines = []

    def env(self):
        return mock.Mock(sleep=lambda s: None)

    def say(self, *lines):
        self.lines.extend(lines)

    warn = say


class _Lock:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FixTryCapTests(unittest.TestCase):
    def run_fix(self, outcome):
        ctx = _Ctx()
        results = ["failed"]
        with mock.patch.multiple(gl, _need_goal=mock.DEFAULT, _need_task=mock.DEFAULT, _exists=mock.DEFAULT,
                                 _fix_needs_failed=mock.DEFAULT, _guard=mock.DEFAULT, _tamper_check=mock.DEFAULT,
                                 _housekeeping=mock.DEFAULT), \
                mock.patch.object(gl, "_fix_results", side_effect=lambda *a: list(results)), \
                mock.patch.object(gl.gr, "task_try_locks", return_value=_Lock()), \
                mock.patch.object(gl.gr, "waited_goal_lock", return_value=_Lock()), \
                mock.patch.object(gl.gr, "run_fix_try", return_value=outcome):
            code = gl.fix_run(ctx, "G-0001", "T-01")
        return code, ctx.lines

    def test_a_worktree_cap_hit_is_one_line_and_never_counted(self):
        # G-0681a (on purpose): the try now sweeps itself before it ends as worktree_cap, so this word means nothing could be given back.
        # The old line promised "starts again after the cleanup" although no cleanup ran; the refusal is now an AskFirst that the loop backs off on.
        with self.assertRaises(gl.AskFirst) as e:
            self.run_fix(gr.Outcome(3, "failed", "builder", "worktree_cap"))
        text = str(e.exception)
        self.assertIn("NOT counted", text)
        self.assertNotIn("starts again after the cleanup", text)
        self.assertIn("none could be given back", text)
        self.assertIn("Fix tries: 1 (1 failed)", text)

    def test_another_refusal_keeps_its_old_line(self):
        _code, lines = self.run_fix(gr.Outcome(3, "failed", "builder", "check_unclear"))
        self.assertIn("no fix try of task T-01 of goal G-0001 was counted (check_unclear)", lines[0])


class DeniedBuilderTests(unittest.TestCase):
    def test_a_denied_builder_is_out_for_the_day_and_says_so_once(self):
        with tempfile.TemporaryDirectory() as d:
            now = int(time.time())
            run = _Run()
            run.root = Path(d)
            run.env = mock.Mock(now=lambda: now, when=lambda: time.strftime("%Y-%m-%d", time.gmtime(now)))
            run.builder_now = lambda: "u-agy-build"
            run.bench_denied_builder = gr._Run.bench_denied_builder.__get__(run)
            run.bench_denied_builder()
            self.assertEqual(len(run.said), 1)
            self.assertIn("out as a builder for the next 4 hours", run.said[0])
            self.assertIn("u-agy-build", roleseats.out_today(Path(d), now=now))
            until = roleseats.back_at(Path(d), "u-agy-build")
            self.assertEqual(until, now + gr.HARD_FAULT_S)

    def test_a_note_never_raises(self):
        run = _Run()
        run.env = None
        run.builder_now = lambda: "u-x"
        gr._Run.bench_denied_builder(run)
        self.assertEqual(run.said, [])

    def test_the_owner_table_keeps_the_allow_flag_as_owner_decision(self):
        kind, _next, why = needsyou.TABLE["helper_denied"]
        self.assertEqual(kind, needsyou.OWNER)
        self.assertIn("benched", why)


if __name__ == "__main__":
    unittest.main()
