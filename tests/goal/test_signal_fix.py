"""G-0329 T-02: a signalled builder run is followed by a fix try that starts.

A signal cuts the first build after the builder wrote its work. The
supervisor commits that work on the task branch, so the tree is clean.
The task resumes to failed, and the next fix try starts from that commit
instead of stopping as dirty.
"""

import time
import unittest
from pathlib import Path

from tests.goal import runsupport as rs
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import goalwatch as gw


class SignalFixTests(rs.RunCase):
    def written(self, goal):
        """The steps of a builder that wrote its files and its status part, then went quiet."""
        steps = rs.builder_steps(goal, "T-01")
        return steps[:-3] + [{"silent": 7}]

    def signal_when_written(self, goal, rel, text=None, tick=3):
        """Set the signal once the fake builder has written `rel`, never before. The builder is a real process and
        the clock is fake, so a signal fixed to a tick can land before its first write on a slow machine."""
        path = Path(self.port.worktree_path(self.root, goal, "T-01")) / rel

        def fire():
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                try:
                    if path.exists() and (text is None or text in path.read_text(encoding="utf-8")):
                        break
                except OSError:
                    pass
                time.sleep(0.01)
            self.env.stop.set("signal")
        self.at_tick(tick, fire)

    def test_a_signalled_builder_run_is_followed_by_a_fix_try_that_starts(self):
        goal = self.approved(1)
        self.make_env([{"steps": self.written(goal), "spend": 1}], policy=gw.Policy(stall_s=10_000))
        self.signal_when_written(goal, "docs-parts/status-log/%s-T-01.md" % goal)
        out = gr.run_task(self.env, goal, "T-01")
        self.assertEqual((out.state, out.reason), ("queued", "resumed"))
        signalled = rs.git(self.root, "rev-parse", "umwayi/g-0001-t-01")
        base = gs.read_task(self.root, goal, "T-01")["base"]
        self.assertNotEqual(signalled, base)

        resumed = self.run_task(goal, "T-01", [{"steps": rs.tester_steps(("fail",)), "spend": 1}])
        self.assertEqual((resumed.state, resumed.reason), ("failed", "tests"))

        self.make_env([{"steps": rs.builder_steps(files={"umwayi/piece1.py": "x = 3\n"}), "spend": 1},
                       {"steps": rs.tester_steps(), "spend": 1},
                       {"steps": rs.check_steps(), "spend": 1}])
        out = gr.run_fix_try(self.env, goal, "T-01")
        self.assertEqual((out.exit, out.state, out.reason), (0, "in review", "checked"))
        self.assertEqual(self.children.started(), 3)
        self.assertEqual(rs.git(self.root, "merge-base", "--is-ancestor", signalled, "umwayi/g-0001-t-01",
                                check=False), "")


if __name__ == "__main__":
    unittest.main()
