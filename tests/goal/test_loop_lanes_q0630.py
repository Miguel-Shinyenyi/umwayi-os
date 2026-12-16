"""Q-0630: a restartable build loop exit keeps the plan lane scheduled.

With lanes, a build loop that exits 3 with the restart line is started
again in the same slice. The plan lane stays scheduled across that
restart. Only when every build loop has truly ended is the plan lane
asked to end after the work in hand.
"""

from __future__ import annotations

import dataclasses
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver
from deploy import notify
from deploy import projects as pj

FAKE = Path(__file__).resolve().parents[2] / "tests" / "data" / "fake_loop.py"
PROJECT = pj.Project("toy", "hackathon", "https://github.com/someone/toy", "umwayi/",
                     "umwayi-project-toy", "queue.md", 50,
                     "0 */6 * * *", True, "MIT")
needs_usr1 = unittest.skipUnless(hasattr(signal, "SIGUSR1"), "no SIGUSR1 on this platform")


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        self.script = Path(self.tmp.name) / "modes"
        self.out, self.spawned, self.procs = [], [], []
        self.addCleanup(self.reap)
        self.clock = 0.0

    def reap(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
            p.wait()
            try:
                p.stdout.close()
            except Exception:
                pass

    def modes(self, *modes):
        self.script.write_text("\n".join(modes), encoding="utf-8")

    def spawn(self, argv, environ):
        self.spawned.append((argv, environ))
        p = subprocess.Popen([sys.executable, str(FAKE), *argv[3:]], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT,
                             env=dict(os.environ, FAKE_LOOP=str(self.script)),
                             start_new_session=True, text=True)
        self.procs.append(p)
        return p

    def spawn_in_order(self, argv, environ):
        before = self.script.read_text(encoding="utf-8")
        p = self.spawn(argv, environ)
        for _ in range(500):
            if self.script.read_text(encoding="utf-8") != before or p.poll() is not None:
                break
            time.sleep(0.01)
        return p

    def clone(self, repo, root):
        os.makedirs(os.path.join(root, ".git"), exist_ok=True)
        return True

    def sleep(self, seconds):
        self.clock += seconds
        time.sleep(0.02)

    def driver(self, project=PROJECT, slice_s=400, **kw):
        args = dict(out=self.out.append, spawn=self.spawn, clone=self.clone,
                    mono=lambda: self.clock, sleep=self.sleep,
                    today=lambda: "2026-12-11", environ={notify.TOPIC_ENV: "t" * 24})
        args.update(kw)
        return driver.Driver(project, self.home, slice_s, **args)

    def lanes(self, loops=1, **kw):
        return self.driver(dataclasses.replace(PROJECT, loops=loops, lanes=True), **kw)

    def lane_words(self):
        return [env.get(driver.LANE_ENV) for _argv, env in self.spawned]


@needs_usr1
class RestartKeepsPlanLaneTests(Case):
    def test_restartable_build_exit_restarts_build_and_keeps_plan_lane(self):
        self.modes("restart", "drain", "exit 0")
        d = self.lanes(slice_s=400)
        d.spawn = self.spawn_in_order
        r = d.run()
        self.assertEqual(r.exit, 0, self.out)
        self.assertEqual(r.restarts, 1, self.out)
        self.assertEqual(len(self.spawned), 3, self.out)
        self.assertEqual(self.lane_words(), ["build", "plan", "build"], self.out)
        text = "\n".join(self.out)
        self.assertIn("main moved. The loop is started again", text)
        self.assertLess(text.index("main moved. The loop is started again"),
                        text.index("every build loop ended"), text)
        drains = [line for line in self.out if "Loop: asked to end after the work in hand" in line]
        self.assertEqual(len(drains), 1, self.out)

    def test_restartable_build_exit_after_warmup_keeps_plan_lane(self):
        self.modes("restart", "drain", "exit 0")
        d = self.lanes(slice_s=400)
        d.spawn = self.spawn_in_order
        with mock.patch.object(driver, "PLAN_END_AFTER_S", 0):
            r = d.run()
        self.assertEqual(r.exit, 0, self.out)
        self.assertEqual(r.restarts, 1, self.out)
        self.assertEqual(len(self.spawned), 3, self.out)
        self.assertEqual(self.lane_words(), ["build", "plan", "build"], self.out)
        text = "\n".join(self.out)
        self.assertIn("main moved. The loop is started again", text)
        self.assertLess(text.index("main moved. The loop is started again"),
                        text.index("every build loop ended"), text)
        drains = [line for line in self.out if "Loop: asked to end after the work in hand" in line]
        self.assertEqual(len(drains), 1, self.out)

    def test_all_build_loops_ended_still_asks_plan_lane_to_end(self):
        self.modes("exit 0", "drain")
        d = self.lanes(slice_s=400)
        d.spawn = self.spawn_in_order
        r = d.run()
        self.assertEqual(r.exit, 0, self.out)
        self.assertEqual(r.restarts, 0, self.out)
        self.assertEqual(len(self.spawned), 2, self.out)
        self.assertEqual(self.lane_words(), ["build", "plan"], self.out)
        self.assertEqual(len([line for line in self.out if "every build loop ended" in line]), 1,
                         self.out)
        self.assertEqual(len([line for line in self.out
                              if "Loop: asked to end after the work in hand" in line]), 1, self.out)


@needs_usr1
class RestartNeverEndsPlanLaneTests(Case):
    def test_restartable_exit_past_the_rate_cap_never_ends_the_plan_lane(self):
        self.modes("restart", "drain")
        d = self.lanes(slice_s=400)
        d.spawn = self.spawn_in_order
        with mock.patch.object(driver, "MAX_RESTARTS", 0):
            r = d.run()
        self.assertEqual((r.exit, r.reason, r.restarts), (3, "slice_end", 0), self.out)
        self.assertEqual(len(self.spawned), 2, self.out)
        self.assertEqual(self.lane_words(), ["build", "plan"], self.out)
        self.assertEqual(len([line for line in self.out if "every build loop ended" in line]), 0,
                         self.out)
        self.assertEqual(len([line for line in self.out
                              if "Loop: asked to end after the work in hand" in line]), 1, self.out)

    def test_exit_3_without_the_restart_line_still_ends_the_plan_lane(self):
        self.modes("exit 3", "drain")
        d = self.lanes(slice_s=400)
        d.spawn = self.spawn_in_order
        r = d.run()
        self.assertEqual((r.exit, r.reason, r.restarts), (3, "loop_asked", 0), self.out)
        self.assertEqual(len(self.spawned), 2, self.out)
        self.assertEqual(self.lane_words(), ["build", "plan"], self.out)
        self.assertEqual(len([line for line in self.out if "every build loop ended" in line]), 1,
                         self.out)
        self.assertEqual(len([line for line in self.out
                              if "Loop: asked to end after the work in hand" in line]), 1, self.out)

    def test_build_exit_3_with_unread_output_does_not_count_as_ended(self):
        d = self.lanes(slice_s=400)
        proc = mock.Mock()
        proc.poll.return_value = 3
        reader = mock.Mock()
        reader.is_alive.return_value = True
        plan = (mock.Mock(), [], mock.Mock())
        self.assertFalse(d._builds_truly_ended([(proc, [], reader), plan]))
        reader.is_alive.return_value = False
        self.assertTrue(d._builds_truly_ended([(proc, [], reader), plan]))
        self.assertFalse(d._builds_truly_ended(
            [(proc, ["Start it with: umwayi goal loop all"], reader), plan]))


if __name__ == "__main__":
    unittest.main()
