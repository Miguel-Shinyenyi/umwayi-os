"""G-0711d: repairs of the integration branch hub/g0711-int after the audit. Fakes only (planted roots, a fake clock, fake agents as child
processes); no network, no helper.
1 the S1 and P2 merge: one constant for the same-platform line, the flag kept through a reseat and a rebuilt row, a fault of agents.yaml fails closed
3 the review lane keys `pr:N` and `plan:G` are the keys the real rows carry
4 the slice length of a line does not move with a few seconds of boot
5 the amendment lane runs in the review lane right after the pull requests
6 the container sends SIGTERM first, SIGKILL after the grace
7 the fix prompt after a proxy_body try asks for a smaller request
8 a builder that exits 0 after a commit that changed nothing, last refusal by the proxy, ends as proxy_body; judge marks do not bench a helper"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from deploy import container, driver, judgeslice, rootstate, shadow
from tests import test_deploy_driver as base
from tests import test_g0710a_already_done as ad
from tests.test_g0705k_quorum_fallback import BUILDER, GUIDE, SPARE, VIBE, Base
from umwayi import goalfix as gf, panel, roleseats


class SamePlatformMerge(Base):
    NAMES = [BUILDER, GUIDE, SPARE, VIBE]

    def test_the_counter_and_the_line_share_one_constant(self):  # old code: two strings, the counter read the old words
        self.assertIs(driver.SAME_PLATFORM_LINE, shadow.SAME_PLATFORM_START)
        line = shadow.LINE_SAME_PLATFORM % ("queue Q-1", "claude-code")
        self.assertTrue(line.startswith(driver.SAME_PLATFORM_LINE))
        d = driver.Driver.__new__(driver.Driver)
        d.same_platform_votes = d.vote_asks = d.vote_count = 0
        d.note_vote(line)
        self.assertEqual(d.same_platform_votes, 1)

    def test_a_reseat_keeps_the_both_yes_flag(self):  # old code: reseated_fallback set same_platform False
        self.limit = {VIBE}
        roles = panel.Roles(BUILDER, (GUIDE, VIBE))
        got = shadow.reseated_fallback(self.root, BUILDER, self.NAMES, roles, [VIBE])
        self.assertEqual(got.judges, (GUIDE, SPARE))
        self.assertTrue(got.same_platform)
        flagged = panel.Roles(BUILDER, (GUIDE, SPARE), same_platform=True)
        self.assertTrue(shadow.reseated_fallback(self.root, BUILDER, self.NAMES, flagged, []).same_platform)

    def test_a_rebuilt_row_keeps_the_flag(self):  # old code: the roles of a kept row had no flag
        file = Path(self.root, "votes.jsonl")
        roles = panel.Roles(BUILDER, (GUIDE, SPARE), same_platform=True, by_agent=True)
        yes = panel.Verdict("accept", ("ok",), "fine")
        self.assertTrue(shadow.keep_vote(file, 7, "a" * 40, "seed", roles, yes, yes, 1))
        kept = shadow._kept_from_today(file, 7, "a" * 40, self.root)
        self.assertIsNotNone(kept)
        self.assertTrue(kept[0].same_platform)

    def test_a_fault_of_the_agents_file_fails_closed(self):  # old code: the fault returned the roles with the flag False
        same = panel.Roles(BUILDER, (GUIDE, SPARE))
        self.assertTrue(shadow._same_voice(self.root, same).same_platform)
        self.assertFalse(shadow._same_voice(self.root, panel.Roles(BUILDER, (GUIDE, VIBE))).same_platform)
        Path(self.root, "agents.yaml").write_text("not: [valid", encoding="utf-8")
        self.assertTrue(shadow._same_voice(self.root, same).same_platform)


class ReviewKeys(base.Case):
    def test_the_lane_keys_are_the_keys_of_the_rows_the_panel_writes(self):
        d = self.driver()
        d.home.mkdir(parents=True, exist_ok=True)
        file = d.home / driver.SHADOW_FILE
        state = rootstate.RootState(False, 0, (), {}, ("G-0007", "G-0008"), {("G", "T-01"): 576, ("G", "T-02"): 577})
        with mock.patch.object(rootstate, "read", return_value=state):
            self.assertEqual(d.open_pull_numbers(), {"pr:576", "pr:577", "plan:G-0007", "plan:G-0008"})
            shadow.append_row(file, panel.shadow_row(576, panel.CLASSES[0], panel.MERGE, True))  # what `shadow.judge` writes for a pull request
            shadow.append_row(file, panel.vote_row("plan", "G-0007", None, panel.MERGE, None))  # what the plan vote writes
            self.assertEqual(d.open_pull_numbers(), {"pr:577", "plan:G-0008"})


class SliceFigure(unittest.TestCase):
    def test_a_few_seconds_of_boot_do_not_move_the_slice(self):  # old code: 3594
        self.assertEqual(driver.effective_slice_s(3600, 100.0, 106.0), 3600)
        self.assertEqual(driver.effective_slice_s(3600, 100.0, 460.0), 3240)
        self.assertEqual(driver.effective_slice_s(3600, 100.0, 100.0 + driver.BOOT_NOISE_S), 3600 - driver.BOOT_NOISE_S)


class AmendOrder(base.Case):
    def steps(self):
        order = []
        d = self.driver()
        d.root.mkdir(parents=True, exist_ok=True)
        d.vote_early = lambda *a, **k: order.append("early")
        d.judge_new = lambda *a, **k: order.append("pulls")
        d.merge_judged = lambda *a, **k: None
        d.amend_lane = lambda: order.append("amend")
        d.vote_waiting = lambda *a, **k: order.append("answers" if k.get("phase") == "answers" else "queue")
        d.pull_waits_in_lane = lambda: False
        d.save_review_phases = lambda: None
        return d, order

    def test_the_review_lane_runs_the_amendments_after_the_pull_requests_and_before_the_queue(self):  # old code: no amend in the lane
        d, order = self.steps()
        d.review_steps()
        self.assertEqual(order, ["early", "pulls", "amend", "queue"])  # `queue` stands for the plans and queue rows of `vote_waiting`

    def main_steps(self, d):
        d.end_lines_due = lambda: False
        d._timed = lambda name, fn: fn()
        d.out = lambda line: None
        with mock.patch.object(driver.judgelog, "unasked_lines", lambda root: []):
            try:
                d._panel_steps(0, d.mono())
            except Exception:  # noqa: BLE001  only the order of the first steps is read
                pass

    def test_the_main_steps_skip_what_the_lane_did(self):
        d, order = self.steps()
        d.review_steps()
        self.assertTrue(d.amend_done_early())
        order.clear()
        self.main_steps(d)
        self.assertNotIn("amend", order)

    def test_the_main_steps_run_it_after_the_pull_requests_when_the_lane_did_not(self):
        d, order = self.steps()
        self.assertFalse(d.amend_done_early())
        self.main_steps(d)
        self.assertLess(order.index("pulls"), order.index("amend"))
        self.assertLess(order.index("amend"), order.index("queue"))


class TermFirst(unittest.TestCase):
    SCRIPT = ("import signal, sys, time\n"
              "def h(*a):\n open(sys.argv[1], 'w').write('term'); sys.exit(0)\n"
              "signal.signal(signal.SIGTERM, h)\n"
              "open(sys.argv[2], 'w').write('up')\n"
              "time.sleep(60)\n")

    def test_the_timeout_sends_term_first_and_the_handler_runs(self):  # old code: SIGKILL, the handler never ran
        d = tempfile.mkdtemp()
        mark, up = os.path.join(d, "mark"), os.path.join(d, "up")
        stop = [False]

        def start():
            return container._run([sys.executable, "-c", self.SCRIPT, mark, up], timeout=2)
        with mock.patch.object(container, "TERM_GRACE_S", 10):
            with self.assertRaises(subprocess.TimeoutExpired):
                start()
        self.assertTrue(os.path.exists(up))
        self.assertEqual(Path(mark).read_text(), "term")
        del stop

    def test_a_child_that_ignores_term_is_killed_after_the_grace(self):
        d = tempfile.mkdtemp()
        script = "import signal, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\ntime.sleep(60)\n"
        began = time.monotonic()
        with mock.patch.object(container, "TERM_GRACE_S", 1):
            with self.assertRaises(subprocess.TimeoutExpired):
                container._run([sys.executable, "-c", script], timeout=1)
        self.assertLess(time.monotonic() - began, 20)
        self.assertEqual(container._run([sys.executable, "-c", "pass"], timeout=30), 0)
        del d


class ProxyBodyNext(unittest.TestCase):
    def test_the_next_try_is_told_to_read_less(self):  # old code: only `Try 1 failed (proxy_body).`
        lines = gf.history_lines([(1, "proxy_body", None)], (), (), ())
        text = "\n".join(lines)
        self.assertIn("Try 1 failed (proxy_body)", text)
        self.assertIn("Read fewer files", text)
        self.assertIn("largest file", text)

    def test_other_causes_are_not_told_it(self):
        self.assertNotIn("Read fewer files", "\n".join(gf.history_lines([(1, "no_commit", None)], (), (), ())))


class JudgeMarks(unittest.TestCase):
    def test_only_builder_and_tester_marks_bench_a_helper(self):  # old code: three judge marks benched the helper
        root = tempfile.mkdtemp()
        from umwayi import agents
        names = ("u-a-claude", "u-b-claude", "u-c-claude")
        now = int(time.time())
        loaded = [mock.Mock(platform="claude-code", provider=None) for _ in names]
        for a, n in zip(loaded, names):
            a.name = n
        for n in names[:2]:
            roleseats.mark_not_ready(root, n, "exit_2", now=now, role="judge")
        roleseats.mark_not_ready(root, names[2], "exit_2", now=now)
        self.assertEqual(roleseats.failing_helpers(root, loaded, now), {})
        roleseats.mark_not_ready(root, names[0], "exit_2", now=now)
        roleseats.mark_not_ready(root, names[1], "exit_2", now=now)
        self.assertEqual(len(roleseats.failing_helpers(root, loaded, now)), 1)
        del agents


class CommittedThenRefused(ad.Idle):
    def test_exit_0_after_a_commit_that_changed_nothing_with_a_refusal_last_is_proxy_body(self):  # old code: already_done
        goal = self.builder_failed_task()
        steps = [{"print": ad.OVER}, {"git": ["commit", "--allow-empty", "-q", "-m", "work"]}, {"print": ad.OVER}, {"exit": 0}]
        with ad.satisfied():
            o = self.idle_try(goal, steps)
        self.assertEqual(o.word, "proxy_body", o)

    def test_a_commit_with_no_refusal_is_not_proxy_body(self):
        goal = self.builder_failed_task()
        steps = [{"print": "all done"}, {"git": ["commit", "--allow-empty", "-q", "-m", "work"]}, {"exit": 0}]
        with ad.satisfied():
            o = self.idle_try(goal, steps)
        self.assertNotEqual(o.word, "proxy_body", o)


if __name__ == "__main__":
    unittest.main()
