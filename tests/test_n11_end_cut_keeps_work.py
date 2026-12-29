"""N-11 (guide review G-0419 note 3): END_STOP_MARGIN_S is 90 s (`umwayi/goalrun.py`, `END_CUT`). A builder still running at the cut is stopped.
What the stop keeps, said by tests (a real git root, a fake helper that is a real child, a fake clock):

1. The WIP commit keeps EVERY changed file of the task's scope (not only the first), and the task goes back to `queued` (resumed) with the work kept
   in a clean worktree. The WIP commit holds the files of the scope; the files it leaves are kept by the supervisor's own commit that follows.
2. A builder that had already written and committed its whole answer when the cut came loses nothing: its own commit is the tip, nothing is dirty.
3. A builder that ended on its own before the cut tick is read as it always was (the poll of the child comes before the cut in the watch).
"""
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import runsupport as rs
from umwayi import goalrun as gr, goalstate as gs, goalwatch as gw

STATUS = "docs-parts/status-log/G-0001-T-01.md"


class EndCutKeepsWork(rs.RunCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(gr.END_ASK.clear)
        gr.END_ASK.clear()

    def ask_after(self, goal, rel):
        path = Path(self.port.worktree_path(self.root, goal, "T-01")) / rel

        def fire():
            import time
            end = time.monotonic() + 30
            while time.monotonic() < end and not path.exists():
                time.sleep(0.01)
            gr.END_ASK.set()
        self.at_tick(3, fire)

    def run_cut(self, steps):
        goal = self.approved(1)
        self.make_env([{"steps": steps, "spend": 1}], policy=gw.Policy(stall_s=10_000))
        self.ask_after(goal, "umwayi/piece1.py")
        with mock.patch.object(gr, "END_CUT", [self.clock() + 6], create=True):
            out = gr.run_task(self.env, goal, "T-01")
        return goal, out

    def test_the_wip_commit_keeps_every_changed_file_and_the_task_goes_back_to_queued(self):
        steps = [{"write": "umwayi/piece1.py", "text": "x = 1\n"}, {"write": "tests/goal/test_piece1.py", "text": "y = 2\n"},
                 {"write": STATUS, "text": rs.STATUS_PART}, {"write": "umwayi/outside.py", "text": "z = 3\n"}, {"silent": 60}]
        goal, out = self.run_cut(steps)
        self.assertEqual((out.state, out.word), ("queued", "signal_received"))
        names = rs.git(self.root, "diff", "--name-only", "main", "umwayi/g-0001-t-01").split()
        for rel in ("umwayi/piece1.py", "tests/goal/test_piece1.py", STATUS):
            self.assertIn(rel, names, names)  # every changed file is on the task branch: the scope in the WIP commit, the rest in the supervisor's commit
        wip = rs.git(self.root, "log", "--format=%s", "--name-only", "-2", "umwayi/g-0001-t-01")
        self.assertIn("WIP of a failed builder step", wip)
        said = [l for l in self.out if "were kept in one WIP commit" in l]
        self.assertEqual(len(said), 1, self.out)
        self.assertIn("2 file(s) of the task's scope", said[0])  # the line counts and never names a path
        wt = Path(self.port.worktree_path(self.root, goal, "T-01"))
        self.assertEqual(rs.git(wt, "status", "--porcelain"), "")  # nothing is left dirty: the next try starts clean
        task = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((task["state"], task["reason"]), ("queued", "resumed"))  # it goes on from the kept worktree, as a lost task does

    def test_a_builder_that_had_committed_its_whole_answer_loses_nothing_at_the_cut(self):
        steps = [{"write": "umwayi/piece1.py", "text": "x = 1\n"}, {"write": STATUS, "text": rs.STATUS_PART},
                 {"git": ["add", "-A"]}, {"git": ["commit", "-q", "-m", "work"]}, {"silent": 60}]
        goal, out = self.run_cut(steps)
        self.assertEqual((out.state, out.word), ("queued", "signal_received"))
        wt = Path(self.port.worktree_path(self.root, goal, "T-01"))
        self.assertEqual(rs.git(wt, "log", "-1", "--format=%s"), "work")  # its own commit is the tip: the answer is kept, not lost
        self.assertEqual(rs.git(wt, "status", "--porcelain"), "")
        self.assertIn("umwayi/piece1.py", rs.git(self.root, "show", "--name-only", "--format=", "umwayi/g-0001-t-01"))

    def test_a_builder_that_ended_before_the_cut_is_read_as_before(self):
        goal = self.approved(1)
        self.make_env([{"steps": rs.builder_steps(), "spend": 1}, {"steps": rs.tester_steps(), "spend": 1},
                       {"steps": rs.check_steps(), "spend": 1}])
        gr.END_ASK.set()
        with mock.patch.object(gr, "END_CUT", [self.clock() + 100000], create=True):
            out = gr.run_task(self.env, goal, "T-01")
        self.assertNotEqual(out.word, "signal_received")
        self.assertEqual(out.state, "in review")


if __name__ == "__main__":
    unittest.main()
