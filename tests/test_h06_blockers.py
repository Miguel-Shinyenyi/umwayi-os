"""H-06 (e2e50: green pull request #597, accepted by both judges, was never merged for 40 minutes because CLOSED draft #595 of a task that
needs the owner sat first in the number ordered list and the pass returned after it). Fakes only: no network, no helper.

1. A pull request that is not open on GitHub is left out of judging, waiting and ordering (`live_pulls`); GitHub not answering keeps it.
2. A refusal that cost no judge ask does not end the pass.
3. `ci_running` is False for a pull request that is not open; a refused pull request costs no wait for its checks.
4. The merge step refuses a CLOSED pull request first, with the word `closed`, and the driver does not count that against the day's asks.
6. The watcher file is taken only after the guards pass; a head still ready one pass later is written once more.
7. `panel_work` is False for a CLOSED draft with no vote.
5 and 9 are design notes (docs/research-h06.md); no code changed.
"""
import dataclasses
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, ghbatch, notify, panelstep, projects as pj, rootstate, shadow
from tests.test_panel import NAMES, fake_platforms
from tests.test_panelstep import Case as StepCase
from umwayi import goalstate as gs, mergewatch, panel

HEAD = "a" * 40
H596 = "b" * 40
H597 = "c" * 40
PROJECT = pj.Project("toy", "hackathon", "https://github.com/someone/toy", "umwayi/", "umwayi-project-toy", "queue.md", 50,
                     "0 */6 * * *", True, "MIT")
READY = {"state": "OPEN", "draft": False, "pending": 0, "failed": 0, "green": True, "merge_state": "CLEAN", "owner_stop": False}


class FakeBatch:
    """The reader of GitHub: `states` maps a number to OPEN, CLOSED or MERGED; a number that is missing cannot be told (None)."""

    def __init__(self, states, running=None, facts=None):
        self.states, self.running, self.facts, self.looked = states, running or {}, facts, []

    def drop(self):
        self.dropped = getattr(self, "dropped", 0) + 1  # audit of e50: a merge forgets what the batch read

    def state(self, root, number):
        self.looked.append(number)
        return self.states.get(number)

    def ci_running(self, root, number):
        return self.running.get(number, False)

    def own_pr_facts(self, root, number):
        return dict(READY) if self.facts is None else self.facts


class Lane(unittest.TestCase):
    """Three pull requests of the loop: #595 a CLOSED draft of a task that needs the owner, #596 refused at its head, #597 green with two accepts."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home"
        (self.home / "root").mkdir(parents=True)
        self.said, self.clock = [], 1000.0
        self.tasks = {("G-0001", "T-01"): "needs owner", ("G-0002", "T-01"): "in review", ("G-0003", "T-01"): "in review"}
        self.pulls = {("G-0001", "T-01"): 595, ("G-0002", "T-01"): 596, ("G-0003", "T-01"): 597}
        self.heads = {595: HEAD, 596: H596, 597: H597}
        self.batch = FakeBatch({595: "CLOSED", 596: "OPEN", 597: "OPEN"})
        for patch in (mock.patch.object(rootstate, "read", lambda *a, **k: rootstate.RootState(False, 0, (), dict(self.tasks), (), dict(self.pulls))),
                      mock.patch.object(gs, "builder_of", return_value="claude-code"),
                      mock.patch.object(shadow, "platforms_of", fake_platforms),
                      mock.patch.object(panelstep, "_gh_head", lambda root, n: self.heads.get(n))):
            patch.start()
            self.addCleanup(patch.stop)
        for n in (595, 596, 597):
            self.row(n)
        self.vote(597, H597)

    def row(self, number):
        with open(self.home / driver.SHADOW_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(panel.shadow_row(number, "docs", "merge", True)) + "\n")

    def vote(self, number, head, verdicts=("accept", "accept")):
        votes = [{"agent": a, "verdict": v, "codes": ["ok"], "line": "x"} for a, v in zip(("opencode", "muse-code"), verdicts)]
        with open(self.home / shadow.VOTES, "a", encoding="utf-8") as f:
            f.write(json.dumps({"pr": number, "head": head, "round": 1, "day": shadow._today(), "judges": ["opencode", "muse-code"],
                                "votes": votes}) + "\n")

    def refuse(self, number, head, why="gate_asks"):
        (self.home / driver.MERGE_ASKED).write_text(json.dumps({str(number): head, f"{number}:why": why}), encoding="utf-8")

    def make(self, merges=True):
        project = dataclasses.replace(PROJECT, panel=tuple(NAMES), panel_merges=merges)
        d = driver.Driver(project, self.home, 1000, out=self.said.append, post=lambda u, dd, h: 200, environ={notify.TOPIC_ENV: "t" * 24},
                          mono=lambda: self.clock, sleep=lambda s: None)
        d.now = lambda: self.clock
        d.__dict__["_pr_batch"] = self.batch
        return d


class Item1ClosedPassedOver(Lane):
    def test_live_pulls_leaves_out_closed_and_merged_and_keeps_what_github_cannot_tell(self):
        d = self.make()
        state = rootstate.read(None, None)
        self.assertEqual(sorted(d.live_pulls(state).values()), [596, 597])
        self.batch.states = {595: "MERGED", 596: None, 597: "OPEN"}
        self.assertEqual(sorted(d.live_pulls(state).values()), [596, 597])  # merged: left to record_merged; None: fail open
        self.batch.states = {}
        self.assertEqual(sorted(d.live_pulls(state).values()), [595, 596, 597])  # GitHub cannot be asked: nothing dropped
        self.assertEqual(sorted(d.merge_pulls(state).values()), [595, 596, 597])  # record_merged and merge_outside still see all

    def test_loop_pulls_and_own_numbers_skip_a_closed_pull_request_and_a_line_says_so_once_for_each_pass(self):
        d = self.make()
        self.assertEqual(d.own_numbers(), [596, 597])
        state = rootstate.read(None, None)
        d.loop_pulls(state, say=True)
        d.loop_pulls(state, say=True)
        line = "Panel: pull request #595 is closed, so it is passed over; its task waits for the loop."
        self.assertEqual([x for x in self.said if "#595" in x], [line])

    def test_judge_new_asks_no_judge_for_a_closed_pull_request(self):
        for p in (596, 597):
            self.pulls.pop(next(k for k, v in self.pulls.items() if v == p))
        (self.home / driver.SHADOW_FILE).write_text("", encoding="utf-8")
        d = self.make()
        asked = []
        d.judge_new(judge=lambda root, number, *a, **kw: asked.append(number), running=lambda root, n: False)
        self.assertEqual(asked, [])  # old code: [595]

    def test_a_closed_own_pull_request_does_not_look_outside(self):
        d = self.make()
        own = set(d.merge_pulls(rootstate.read(None, None)).values())
        self.assertIn(595, own)  # merge_outside reads this set: #595 stays the loop's own


class Item7PanelWork(Lane):
    def test_a_closed_draft_with_no_vote_is_no_work_for_the_panel(self):
        self.pulls = {("G-0001", "T-01"): 595}
        self.tasks = {("G-0001", "T-01"): "in review"}  # a task that needs the owner has the plan and answer votes of its own
        (self.home / driver.SHADOW_FILE).write_text("", encoding="utf-8")
        (self.home / shadow.VOTES).write_text("", encoding="utf-8")
        self.batch.running = {595: True}  # a draft: the old reader said running for ever
        d = self.make()
        with mock.patch.object(driver.Driver, "panel_ok", return_value=True):
            self.assertFalse(d.panel_work())  # old code: True (to be read while its checks run)
            self.batch.states = {595: "OPEN"}
            self.assertTrue(d.panel_work())  # the same pull request, open: work


class Item2Refusal(Lane):
    def merge_fn(self, asked, answers):
        def merge(root, number, *a, **kw):
            asked.append(number)
            return answers[number]
        return merge

    def test_the_headline_case_the_green_accepted_pull_request_is_reached_and_nothing_is_judged_for_the_closed_one(self):
        self.refuse(596, H596)
        d = self.make()
        asked = []
        got = d.merge_judged(merge=self.merge_fn(asked, {597: ("merged", "agree")}), running=lambda r, n: False)
        self.assertEqual(got, 1)
        self.assertEqual(asked, [597])  # old code: 595 asked first, its refusal ended the pass
        self.assertEqual(self.batch.dropped, 1)  # audit of e50: a merge makes the batch read again, so the merged pull request is not kept as OPEN
        self.assertTrue(any("#595 is closed" in x for x in self.said), self.said)

    def test_a_refusal_goes_on_to_the_next_pull_request_and_a_merge_ends_the_pass(self):
        self.batch.states[595] = "OPEN"
        d = self.make()
        asked = []
        answers = {595: ("not_merged", "gate_asks"), 596: ("not_merged", "gate_asks"), 597: ("merged", "agree")}
        self.assertEqual(d.merge_judged(merge=self.merge_fn(asked, answers), running=lambda r, n: False), 1)
        self.assertEqual(asked, [595, 596, 597])  # old code: [595]

    def test_a_pass_that_only_refused_still_looks_outside(self):
        # Q-1870: `handled or merge_outside(...)` skipped the outside step after a refusal-only pass
        self.batch.states[595] = "OPEN"
        answers = {595: ("not_merged", "gate_asks"), 596: ("not_merged", "gate_asks"), 597: ("not_merged", "gate_asks")}
        calls = []
        d = self.make()
        with mock.patch.object(driver.Driver, "merge_outside", side_effect=lambda **kw: calls.append(kw) or 0):
            got = d.merge_judged(merge=self.merge_fn([], answers), running=lambda r, n: False)
        self.assertEqual(len(calls), 1)  # old code: 0 calls
        self.assertEqual(got, 3)

    def test_a_fault_in_the_outside_step_keeps_what_a_refusal_only_pass_handled(self):
        self.batch.states[595] = "OPEN"
        answers = {595: ("not_merged", "gate_asks"), 596: ("not_merged", "gate_asks"), 597: ("not_merged", "gate_asks")}
        d = self.make()
        with mock.patch.object(driver.Driver, "merge_outside", side_effect=RuntimeError("x")):
            got = d.merge_judged(merge=self.merge_fn([], answers), running=lambda r, n: False)
        self.assertEqual(got, 3)  # a fault in the outside step keeps what the pass handled
        self.assertTrue(any("RuntimeError" in x for x in self.said), self.said)

    def test_a_waiting_veto_window_ends_the_pass(self):
        self.batch.states[595] = "OPEN"
        d = self.make()
        asked = []
        answers = {595: ("not_merged", "gate_asks"), 596: (panelstep.WAITING, H596), 597: ("merged", "agree")}
        self.assertEqual(d.merge_judged(merge=self.merge_fn(asked, answers), running=lambda r, n: False), 1)
        self.assertEqual(asked, [595, 596])
        self.assertEqual(json.loads((self.home / driver.MERGE_WAITS).read_text())["596"]["head"], H596)


class Item3Checks(unittest.TestCase):
    def test_ci_running_is_false_for_a_pull_request_that_is_not_open(self):
        rollup = [{"status": "IN_PROGRESS", "conclusion": ""}]
        for state, want in (("CLOSED", False), ("MERGED", False), ("OPEN", True)):
            d = {"number": 5, "state": state, "isDraft": True, "mergeStateStatus": "CLEAN", "statusCheckRollup": rollup}
            out = subprocess.CompletedProcess([], 0, json.dumps(d), "")
            with mock.patch.object(shadow, "ci_running", ghbatch._ORIG_CI_RUNNING), mock.patch.object(subprocess, "run", return_value=out) as run:
                one = shadow.ci_running("/r", 5)  # the real reader, whatever an earlier test of the same process left on `shadow`
            self.assertIn("state", run.call_args[0][0][-1])  # the field is asked for
            self.assertEqual(one, want, state)  # old code: True for a closed draft
            self.assertEqual(ghbatch.ci_running_from(d), one, state)  # the batch and the single read stay equal


class Item3Wait(Lane):
    def test_a_refused_pull_request_costs_no_wait(self):
        self.batch.states[595] = "OPEN"
        self.pulls = {("G-0002", "T-01"): 596}
        self.refuse(596, H596)
        d = self.make()
        waits = []
        d.wait_for_checks = lambda number, running=None: waits.append(number) or True
        got = d.merge_judged(merge=lambda *a, **k: self.fail("asked"), running=lambda r, n: True)
        self.assertEqual(waits, [])  # old code: the wait ran before the refusal was looked at
        self.assertEqual(got, 0)

    def test_a_pull_request_that_is_not_refused_still_waits(self):
        self.pulls = {("G-0002", "T-01"): 596}
        d = self.make()
        waits = []
        d.wait_for_checks = lambda number, running=None: waits.append(number) or True
        d.merge_judged(merge=lambda *a, **k: self.fail("asked"), running=lambda r, n: True)
        self.assertEqual(waits, [596])


class Item4ClosedWord(StepCase):
    def test_the_merge_step_refuses_a_closed_pull_request_before_any_gate_or_judge(self):
        self.allow()
        self.facts["state"] = "CLOSED"
        self.assertEqual(self.merge(), ("not_merged", "closed"))  # old code: the judges were asked
        self.assertEqual(self.asked, [])
        self.assertEqual(self.merges, [])
        self.assertIn("Panel: pull request #7 was not merged (closed).", self.said)

    def test_an_open_pull_request_is_judged_as_before(self):
        self.allow()
        self.facts["state"] = "OPEN"
        self.assertEqual(self.merge(), ("merged", "agree"))


class Item4DriverWord(Lane):
    def test_the_closed_word_is_not_counted_against_the_day_and_is_not_remembered(self):
        self.pulls = {("G-0003", "T-01"): 597}
        d = self.make()
        got = d.merge_judged(merge=lambda *a, **k: ("not_merged", "closed"), running=lambda r, n: False)
        self.assertEqual(got, 0)
        self.assertEqual(d._ask_counts(), {})  # old code: one ask counted
        self.assertFalse((self.home / driver.MERGE_ASKED).exists() and "597" in (self.home / driver.MERGE_ASKED).read_text())


class Item6Watcher(Lane):
    def test_a_guard_that_ends_the_pass_leaves_the_finding(self):
        mergewatch.write(self.home, [{"pr": 597, "head": H597}], self.clock)
        d = self.make(merges=False)  # a guard: panel_merges is off
        self.assertEqual(d.merge_judged(), 0)
        self.assertEqual([e["pr"] for e in mergewatch.read(self.home)], [597])  # old code: taken and lost
        d = self.make()
        with mock.patch.object(driver.Driver, "stop_asked", return_value=True):
            self.assertEqual(d.merge_judged(), 0)
        self.assertEqual([e["pr"] for e in mergewatch.read(self.home)], [597])

    def test_a_head_still_ready_one_pass_later_is_written_once_more_and_no_more(self):
        d = self.make()
        self.pulls = {("G-0003", "T-01"): 597}
        self.assertEqual([f["pr"] for f in d.merge_watch(facts_of=lambda r, n: dict(READY), head_of=lambda r, n: H597)], [597])
        mergewatch.take(self.home)  # a pass took it and nothing merged
        self.said.clear()
        d.merge_watch(facts_of=lambda r, n: dict(READY), head_of=lambda r, n: H597)
        self.assertEqual([e["pr"] for e in mergewatch.read(self.home)], [597])  # old code: nothing written again
        self.assertEqual(self.said, [])  # one line for each head
        mergewatch.take(self.home)
        d.merge_watch(facts_of=lambda r, n: dict(READY), head_of=lambda r, n: H597)
        self.assertEqual(mergewatch.read(self.home), [])  # once more only: no spin

    def test_a_refused_head_is_not_written_again(self):
        d = self.make()
        self.pulls = {("G-0003", "T-01"): 597}
        d.merge_watch(facts_of=lambda r, n: dict(READY), head_of=lambda r, n: H597)
        mergewatch.take(self.home)
        self.refuse(597, H597)
        d.merge_watch(facts_of=lambda r, n: dict(READY), head_of=lambda r, n: H597)
        self.assertEqual(mergewatch.read(self.home), [])


class PrBatchStateReal(unittest.TestCase):
    """Audit of e50: `PrBatch.state` run with the real readers: a number the open list does not hold is asked once with `gh pr view`."""

    def setUp(self):
        # an earlier test of the same process may have left a fake on `shadow`: `PrBatch.state` then (rightly) knows nothing, so the real reader is put back
        patch = mock.patch.object(shadow, "ci_running", ghbatch._ORIG_CI_RUNNING)
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_number_missing_from_the_open_list_is_read_once_and_is_closed(self):
        calls = []

        def run(argv, cwd):
            calls.append(argv[:3])
            if argv[2] == "list":
                return 0, json.dumps([{"number": 9, "state": "OPEN", "isDraft": False, "mergeStateStatus": "CLEAN", "statusCheckRollup": []}])
            return 0, json.dumps({"number": 7, "state": "CLOSED", "isDraft": True, "mergeStateStatus": "DIRTY", "statusCheckRollup": []})

        b = ghbatch.PrBatch(clock=lambda: 0.0, run=run)
        self.assertEqual(b.state("/r", 9), "OPEN")
        self.assertEqual(b.state("/r", 7), "CLOSED")
        self.assertEqual(b.state("/r", 7), "CLOSED")
        self.assertEqual([c[2] for c in calls], ["list", "view"])  # one list read, one single read for the number the list lacks

    def test_github_not_answering_keeps_nothing_known(self):
        b = ghbatch.PrBatch(clock=lambda: 0.0, run=lambda argv, cwd: (1, ""))
        self.assertIsNone(b.state("/r", 7))


if __name__ == "__main__":
    unittest.main()
