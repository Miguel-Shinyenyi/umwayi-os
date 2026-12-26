"""G-0256 (queue row Q-0189): a scope failure names its files and a failed helper its exit code, in the owner's why file
only (0600), never in the logbook or the queue."""
import unittest

from tests.goal import runsupport as rs
from umwayi import goalwhy


class WhyTests(rs.RunCase):
    def why(self, goal):
        p = goalwhy.path(self.root, goal, "T-01")
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def everything_else(self):
        text = self.logbook_text()
        q = self.root / "queue.md"
        return text + (q.read_text(encoding="utf-8") if q.exists() else "") + "\n".join(self.out)

    def test_a_file_outside_the_packet_is_named_for_the_owner_only(self):
        goal = self.approved(1)
        steps = rs.builder_steps(files={"umwayi/piece1.py": "x = 1\n", "umwayi/stray_thing.py": "y = 2\n"})
        out = self.run_task(goal, "T-01", [{"steps": steps, "spend": 2}])
        self.assertEqual((out.state, out.reason, out.word), ("failed", "scope", "file_outside_packet"))
        self.assertIn("scope: a changed file is outside the packet or protected: umwayi/stray_thing.py", self.why(goal))
        self.assertEqual(goalwhy.path(self.root, goal, "T-01").stat().st_mode & 0o777, 0o600)
        # G-0706e (NEW-A-09, owner order: print the out of scope files): the printed line names them now; the logbook and the queue still do not
        q = self.root / "queue.md"
        self.assertNotIn("stray_thing", self.logbook_text() + (q.read_text(encoding="utf-8") if q.exists() else ""))
        self.assertIn("scope: 1 file(s) outside the task: umwayi/stray_thing.py.", "\n".join(self.out))

    def test_a_failed_helper_leaves_its_exit_code(self):
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", [{"steps": [{"exit": 7}], "spend": 1}])
        self.assertEqual((out.state, out.word), ("failed", "agent_exit_nonzero"))
        self.assertIn("builder helper ended with exit code 7 (agent_exit_nonzero)", self.why(goal))

    def test_the_last_error_lines_of_a_child_are_read_once_and_bounded(self):
        import sys
        from umwayi import goalrun as gr
        code = "import sys; sys.stderr.write('first\\n' + 'x' * 5000 + '\\nwhy it broke\\nlast line\\n'); sys.exit(3)"
        proc = gr._spawn_helper([sys.executable, "-c", code], self.root, None)
        proc.communicate()
        tail = gr.stderr_tail(proc)
        self.assertEqual(tail[-2:], ["why it broke", "last line"])
        self.assertNotIn("first", tail)  # only the end is kept
        self.assertLessEqual(sum(len(t) for t in tail), gr.STDERR_KEPT)
        self.assertEqual(gr.stderr_tail(proc), [])  # read once, then the file is gone
        quiet = gr._spawn_helper([sys.executable, "-c", "pass"], self.root, None)
        quiet.communicate()
        self.assertEqual(gr.stderr_tail(quiet), [])

    def test_a_failed_real_child_leaves_its_error_lines_in_the_why_file_only(self):
        import sys
        from umwayi import goalrun as gr
        goal = self.approved(1)
        real = rs.ChildDouble.spawn

        def spawn(children, argv, cwd, environ):
            real(children, argv, cwd, environ).kill()  # the ledger entries of the double; its own process is not used
            code = "import sys; sys.stdin.read(); sys.stderr.write('the helper could not sign in\\n'); sys.exit(2)"
            return gr._spawn_helper([sys.executable, "-c", code], cwd, None)

        from unittest import mock
        with mock.patch.object(rs.ChildDouble, "spawn", spawn):
            out = self.run_task(goal, "T-01", [{"steps": [], "spend": 1}])
        self.assertEqual(out.state, "failed")
        self.assertIn("builder error output: the helper could not sign in", self.why(goal))
        # G-0711b (E38-20, owner order: the refusal line names the helper's last words when it printed none): the printed line carries them as words;
        # the logbook and the queue still do not
        q = self.root / "queue.md"
        self.assertNotIn("could not sign in", self.logbook_text() + (q.read_text(encoding="utf-8") if q.exists() else ""))
        self.assertIn("last line: the helper could not sign in", "\n".join(self.out))

    def test_a_task_that_passes_writes_no_why_file(self):
        goal = self.approved(1)
        self.assertEqual(self.run_task(goal, "T-01", self.good_scripts()).exit, 0)
        self.assertEqual(self.why(goal), "")


if __name__ == "__main__":
    unittest.main()
