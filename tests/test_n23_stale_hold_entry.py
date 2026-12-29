"""Q-1906 (e2e55 log line 837: "Slice end hold: the veto window of pull request #601 ended, the merge step runs now", yet #601 was merged
on 2026-12-28). A stale `merge-wait.json` entry whose window ended is returned by `due_windows` and was never looked at by the `gone` check.
Fakes only: a fake clock, no real sleep, no network, no helper.
"""
import tempfile
import types
import unittest
from pathlib import Path

from deploy import driver, projects as pj

PROJECT = pj.Project("toy", "hackathon", "https://github.com/someone/toy", "umwayi/", "umwayi-project-toy", "queue.md", 50,
                     "0 */6 * * *", True, "MIT")
WAITS = "merge-wait.json"


class Case(unittest.TestCase):
    def make(self):
        self.clock = [0.0]
        self.said = []
        self.states = {}
        self.asked = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = driver.Driver(PROJECT, Path(tmp.name), 3000, out=self.said.append, mono=lambda: self.clock[0],
                          sleep=lambda s: self.clock.__setitem__(0, self.clock[0] + s))
        d.now = lambda: 1000.0 + self.clock[0]
        d._slice_deadline = 3000.0
        d.root.mkdir(parents=True, exist_ok=True)
        d.__dict__["_pr_batch"] = types.SimpleNamespace(state=lambda root, n: self.states.get(n, "OPEN"))
        d.merge_judged = lambda *a, **k: self.asked.append(1) or 0
        return d

    def ended(self, d, number=601):
        d._write_json(driver.MERGE_WAITS, {str(number): {"head": "abc123", "at": d.now() - 3600}})  # the window ended an hour ago

    def lines(self, text):
        return [l for l in self.said if text in l]


class StaleEntryTests(Case):
    def test_a_merged_pull_request_gets_one_line_and_its_entry_leaves(self):
        d = self.make()
        self.ended(d)
        self.states[601] = "MERGED"
        d.veto_hold()
        self.assertEqual(self.asked, [])
        self.assertEqual(self.lines("the merge step runs now"), [])
        self.assertEqual(len(self.lines("pull request #601 is already merged, its entry leaves the merge wait")), 1, self.said)
        self.assertEqual(d._merge_waits(), {})

    def test_a_closed_pull_request_gets_the_same_treatment(self):
        d = self.make()
        self.ended(d)
        self.states[601] = "CLOSED"
        d.veto_hold()
        self.assertEqual(self.asked, [])
        self.assertEqual(len(self.lines("pull request #601 is already closed")), 1, self.said)
        self.assertEqual(d._merge_waits(), {})

    def test_an_open_pull_request_still_goes_to_the_merge_step(self):
        d = self.make()
        self.ended(d)
        d.veto_hold()
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(len(self.lines("the veto window of pull request #601 ended, the merge step runs now")), 1, self.said)

    def test_an_unreadable_state_keeps_the_old_behaviour(self):
        d = self.make()
        self.ended(d)

        def boom(root, n):
            raise OSError("no gh")
        d.__dict__["_pr_batch"] = types.SimpleNamespace(state=boom)
        d.veto_hold()
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(self.lines("already"), [])

    def test_a_stale_and_an_open_entry_together(self):
        d = self.make()
        d._write_json(driver.MERGE_WAITS, {"601": {"head": "a", "at": d.now() - 60}, "602": {"head": "b", "at": d.now() - 60}})
        self.states[601] = "MERGED"
        d.veto_hold()
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(len(self.lines("#601 is already merged")), 1, self.said)
        self.assertEqual(len(self.lines("pull request #602 ended")), 1, self.said)

    def test_the_merge_step_drops_a_merged_entry_too(self):
        """Across slices: merge_judged forgets the entry of a pull request that is merged or closed."""
        d = self.make()
        d.merge_judged = types.MethodType(driver.Driver.merge_judged, d)
        d.p = types.SimpleNamespace(panel_merges=True, panel=["a", "b", "c"], id="toy")
        self.ended(d)
        self.states[601] = "MERGED"
        d.stop_asked = lambda: False
        d.panel_ok = lambda: True
        try:
            d.merge_judged()
        except Exception:
            pass
        self.assertEqual(d._merge_waits(), {})


if __name__ == "__main__":
    unittest.main()
