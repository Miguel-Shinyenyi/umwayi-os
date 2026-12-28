"""G-0717x (owner order 2026-12-27, e2e 44: pull request 584 was green, both judges accepted it, and nothing merged it).
Fakes only: no network, no helper. Each test fails on the code of cc1cc990.

1. Two accepts and green checks no longer wait for 20 matching shadow rows.
2. The CI wait and the merge step are not charged to the vote time; a green accepted pull request merges first.
3. The merge watcher finds it, writes `.umwayi/merge-now.json` and says one line; with panel_merges off it says who decides.
"""
import dataclasses
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, notify, panelstep, projects as pj, rootstate, shadow
from tests.test_panel import NAMES, fake_platforms
from tests.test_panelstep import Case as StepCase
from umwayi import goalstate as gs, mergewatch, panel

HEAD = "a" * 40
OTHER = "c" * 40
PROJECT = pj.Project("toy", "hackathon", "https://github.com/someone/toy", "umwayi/", "umwayi-project-toy", "queue.md", 50,
                     "0 */6 * * *", True, "MIT")
READY = {"state": "OPEN", "draft": False, "pending": 0, "failed": 0, "green": True, "merge_state": "CLEAN", "owner_stop": False}


class RowsWaived(StepCase):
    def test_two_accepts_and_green_checks_merge_with_19_rows_where_20_were_needed(self):  # old code: shadow_not_enough
        self.allow()
        self.shadow_rows(19)
        self.assertEqual(self.merge(needed=20), ("merged", "agree"), self.said)
        self.assertEqual(self.merges, [(7, HEAD)])

    def test_two_accepts_and_green_checks_merge_with_no_rows_at_all(self):
        self.allow()
        self.assertEqual(self.merge(), ("merged", "agree"), self.said)

    def test_the_other_conditions_still_hold(self):
        self.allow()
        self.facts["ci_green"] = False
        self.assertEqual(self.merge()[0], "not_merged")
        self.facts["ci_green"] = True
        self.facts["mergeable"] = False
        self.heads = [HEAD, HEAD]
        self.assertEqual(self.merge()[0], "not_merged")
        self.facts["mergeable"] = True
        self.facts["paths"] = ["tests/test_a.py", "rules.yaml"]  # an owner file still goes to the owner
        self.heads = [HEAD, HEAD]
        self.assertEqual(self.merge(), ("not_merged", panel.never_delegated(self.facts["paths"])))
        self.facts["paths"] = ["tests/test_a.py"]
        self.heads = [HEAD, HEAD]
        self.answers = {"muse-code": "reject"}  # one reject is no merge
        self.assertEqual(self.merge()[0], "not_merged")
        self.assertEqual(self.merges, [])

    def test_the_owners_yes_rule_still_holds(self):
        self.assertEqual(self.merge(), ("not_merged", "gate_asks"))  # no Yes rule of the owner, however many accepts
        self.assertEqual(self.merges, [])

    def test_the_veto_window_still_holds(self):
        self.allow()
        (self.root / panelstep.VETO_FILE).write_text("", encoding="utf-8")
        self.assertEqual(self.merge(), ("not_merged", "owner_said_stop"))
        self.assertEqual(self.merges, [])

    def test_rows_waived_is_pure(self):
        ok = panel.Verdict("accept", ("ok",), "x")
        no = panel.Verdict("reject", ("tests_missing",), "x")
        good = {"ci_green": True, "mergeable": True}
        self.assertTrue(panelstep.rows_waived(good, ok, ok))
        self.assertFalse(panelstep.rows_waived(good, ok, no))
        self.assertFalse(panelstep.rows_waived(good, ok, None))
        self.assertFalse(panelstep.rows_waived(dict(good, ci_green=False), ok, ok))
        self.assertFalse(panelstep.rows_waived(None, ok, ok))


class WatchFunctions(unittest.TestCase):
    def cand(self, **kw):
        return dict({"pr": 7, "head": HEAD, "word": "ready", "kept": "merge", "wait_at": None}, **kw)

    def test_pick_keeps_only_green_accepted_heads_outside_a_veto_window(self):
        cands = [self.cand(pr=9), self.cand(pr=7), self.cand(pr=8, word="wait"), self.cand(pr=6, kept="fix"),
                 self.cand(pr=5, head="x"), self.cand(pr=4, wait_at=2000.0), self.cand(pr=3, wait_at=900.0)]
        self.assertEqual(mergewatch.pick(cands, 1000.0), [{"pr": 3, "head": HEAD}, {"pr": 7, "head": HEAD}, {"pr": 9, "head": HEAD}])
        self.assertEqual(mergewatch.pick([None, "x", {}], 0.0), [])

    def test_the_file_is_written_read_and_taken_once(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertEqual(mergewatch.take(home), [])
            self.assertTrue(mergewatch.write(home, [{"pr": 7, "head": HEAD}], 5.0))
            self.assertTrue(mergewatch.write(home, [{"pr": 7, "head": OTHER}, {"pr": 3, "head": HEAD}], 6.0))
            self.assertTrue((Path(home) / ".umwayi" / "merge-now.json").is_file())
            self.assertEqual([(e["pr"], e["head"]) for e in mergewatch.take(home)], [(3, HEAD), (7, OTHER)])
            self.assertEqual(mergewatch.take(home), [])
            (Path(home) / ".umwayi" / "merge-now.json").write_text("{not json", encoding="utf-8")
            self.assertEqual(mergewatch.read(home), [])


class Watcher(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home"
        (self.home / "root").mkdir(parents=True)
        self.clock, self.said = 1000.0, []
        self.pulls = {("G-0001", "T-01"): 7}
        self.facts = dict(READY)
        self.head = HEAD
        self.state = lambda: rootstate.RootState(False, 0, (), {k: "in review" for k in self.pulls}, (), dict(self.pulls))
        for patch in (mock.patch.object(rootstate, "read", lambda *a, **k: self.state()),
                      mock.patch.object(gs, "builder_of", return_value="claude-code"),
                      mock.patch.object(shadow, "platforms_of", fake_platforms),
                      mock.patch.object(shadow, "ci_running", return_value=False),
                      mock.patch.object(shadow, "own_pr_facts", lambda root, n: self.facts),
                      mock.patch.object(panelstep, "_gh_head", lambda root, n: self.head)):
            patch.start()
            self.addCleanup(patch.stop)
        self.plant_vote(7, HEAD)

    def plant_vote(self, number, head, verdicts=("accept", "accept")):
        votes = [{"agent": a, "verdict": v, "codes": ["ok"] if v == "accept" else ["tests_missing"], "line": "x"}
                 for a, v in zip(("opencode", "muse-code"), verdicts)]
        with open(self.home / shadow.VOTES, "a", encoding="utf-8") as f:
            f.write(json.dumps({"pr": number, "head": head, "round": 1, "day": shadow._today(), "judges": ["opencode", "muse-code"],
                                "votes": votes}) + "\n")

    def make(self, merges=True):
        project = dataclasses.replace(PROJECT, panel=tuple(NAMES), panel_merges=merges)
        d = driver.Driver(project, self.home, 1000, out=self.said.append, post=lambda u, dd, h: 200,
                          environ={notify.TOPIC_ENV: "t" * 24})
        d.now = lambda: self.clock
        return d

    def test_a_green_accepted_pull_request_is_told_to_the_merge_step_once(self):  # old code: no watcher
        d = self.make()
        self.assertEqual(d.merge_watch(), [{"pr": 7, "head": HEAD}])
        self.assertIn(f"Merge watcher: pull request #7 is green and accepted at head {HEAD}, the merge step runs now", self.said)
        self.assertEqual([e["pr"] for e in mergewatch.read(self.home)], [7])
        self.assertTrue(d.panel_work())  # the loop is told: the merge step runs now
        mergewatch.take(self.home)
        self.said.clear()
        d.merge_watch()
        self.assertEqual(self.said, [])  # one line for each head
        self.assertEqual([e["pr"] for e in mergewatch.read(self.home)], [7])  # H-06: a head still ready one pass later is written once more
        mergewatch.take(self.home)
        d.merge_watch()
        self.assertEqual(mergewatch.read(self.home), [])  # and once only

    def test_a_new_head_is_told_again(self):
        d = self.make()
        d.merge_watch()
        mergewatch.take(self.home)
        self.head = OTHER
        self.plant_vote(7, OTHER)
        d.merge_watch()
        self.assertTrue(any(OTHER in line for line in self.said), self.said)

    def test_nothing_is_told_when_it_is_not_green_clean_or_accepted(self):
        d = self.make()
        for facts in (dict(READY, pending=2, green=False), dict(READY, failed=1, green=False), dict(READY, draft=True, green=False),
                      dict(READY, merge_state="BEHIND"), dict(READY, state="MERGED")):
            self.facts = facts
            self.assertEqual(d.merge_watch(), [], facts)
        self.facts = dict(READY)
        self.head = OTHER  # the vote is for another head
        self.assertEqual(d.merge_watch(), [])
        self.head = HEAD
        self.plant_vote(7, HEAD, ("accept", "reject"))
        self.assertEqual(d.merge_watch(), [])  # the newest vote at this head is a split
        self.assertEqual(mergewatch.read(self.home), [])

    def test_a_pull_request_inside_its_veto_window_is_not_told(self):
        d = self.make()
        (self.home / driver.MERGE_WAITS).write_text(json.dumps({"7": {"head": HEAD, "at": self.clock + 600}}), encoding="utf-8")
        self.assertEqual(d.merge_watch(), [])

    def test_with_panel_merges_off_it_says_the_owner_decides_once_for_each_head_and_writes_nothing(self):  # E44-30
        d = self.make(merges=False)
        d.merge_watch()
        d.merge_watch()
        line = "Merge watcher: pull request #7 is green and accepted but panel_merges is off for this project; the owner decides"
        self.assertEqual([x for x in self.said if "Merge watcher" in x], [line])
        self.assertEqual(mergewatch.read(self.home), [])

    def test_the_merge_step_takes_the_told_pull_request_first_and_without_a_shadow_row(self):
        self.pulls[("G-0002", "T-01")] = 9  # opened later, accepted
        self.plant_vote(9, HEAD)
        (self.home / driver.SHADOW_FILE).write_text(json.dumps(panel.shadow_row(7, "docs", "merge", True)) + "\n", encoding="utf-8")
        d = self.make()
        asked = []
        found = d.merge_watch()
        self.assertEqual([f["pr"] for f in found], [7, 9])
        mergewatch.take(self.home)
        mergewatch.write(self.home, [{"pr": 9, "head": HEAD}], self.clock)  # only 9 is told
        self.assertEqual(d.merge_judged(merge=lambda root, number, *a, **kw: asked.append(number) or ("merged", "agree")), 1)
        self.assertEqual(asked, [9])  # 9 has no shadow row and is asked first
        self.assertEqual(mergewatch.read(self.home), [])  # taken: it runs once for a finding

    def test_the_green_first_step_asks_the_merge_step_before_anything_else(self):
        d = self.make()
        calls = []
        d.merge_judged = lambda *a, **k: calls.append("merge") or len(mergewatch.take(self.home))
        self.assertEqual(d.merge_green_first(), 1)
        self.assertEqual(calls, ["merge"])
        self.said.clear()
        self.assertEqual(d.merge_green_first(), 1)  # H-06: a head still ready one pass later is written once more
        self.said.clear()
        self.assertEqual(d.merge_green_first(), 0)  # then nothing new for this head

    def test_the_panel_steps_start_with_the_green_pull_request_before_the_votes(self):
        d = self.make()
        order = []
        d.merge_green_first = lambda: order.append("green")
        d.vote_waiting = lambda *a, **k: order.append("vote") or 0
        d.judge_new = lambda *a, **k: order.append("judge") or 0
        d.merge_judged = lambda *a, **k: order.append("merge") or 0
        d.own_pr_pass = lambda *a, **k: 0
        d.amend_lane = lambda *a, **k: 0
        d.say_order = d.say_order_done = d.say_end_lines = lambda *a, **k: None
        d.end_lines_due = lambda: False
        try:
            d._panel_steps(10, d.mono())
        except Exception:  # noqa: BLE001  the lines after the steps need a real slice; only the order matters
            pass
        self.assertEqual(order[0], "green", order)
        self.assertLess(order.index("green"), order.index("vote"))


class VoteClock(unittest.TestCase):
    def test_the_wait_for_checks_is_not_vote_time(self):  # old code: 579 s of waiting used the vote time up
        clock = [0.0]
        project = dataclasses.replace(PROJECT, panel=tuple(NAMES), panel_merges=True)
        with tempfile.TemporaryDirectory() as home:
            d = driver.Driver(project, Path(home), 1000, out=lambda line: None, mono=lambda: clock[0],
                              sleep=lambda s: clock.__setitem__(0, clock[0] + s))
            d._slice_deadline = 1000.0
            self.assertTrue(d.vote_time_ok())  # the clock starts at 0 (the vote share is 600 s)
            clock[0] = 100.0
            ends = [clock[0] + 580.0]
            with mock.patch.object(shadow, "ci_running", lambda root, n: clock[0] < ends[0]):
                self.assertFalse(d.wait_for_checks(7))  # the checks ended
            self.assertGreater(clock[0], 650.0)
            self.assertTrue(d.vote_time_ok())  # 100 s of voting, 580 s of waiting: still inside the 600 s

    def test_the_merge_step_is_not_vote_time(self):
        clock = [0.0]
        with tempfile.TemporaryDirectory() as home:
            d = driver.Driver(PROJECT, Path(home), 4000, out=lambda line: None, mono=lambda: clock[0])
            d._slice_deadline = 4000.0
            self.assertTrue(d.vote_time_ok())  # the vote share of 4000 s is 2400 s
            with d.off_vote_clock():
                clock[0] = 2300.0  # the merge step took 2300 s
            clock[0] = 2500.0
            self.assertTrue(d.vote_time_ok())  # 200 s of voting
            clock[0] = 4001.0
            self.assertFalse(d.vote_time_ok())  # the slice's own end still holds


if __name__ == "__main__":
    unittest.main()
