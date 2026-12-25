"""G-0073 T-01: the checker's error line of an invalid part file is kept in the state event and shown as a `Failure:`
line by `goal fix --read` and in the builder prompt of `goal fix --run`. The line is the part's path and the fixed
message of `goaldocs.PartError`, never the text of the part.

The tasks run through the real supervisor with fake agents as real child processes, in a real git root.
"""

import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, fix_builder
from umwayi import goal as gl
from umwayi import goaldocs
from umwayi import goalfix as gf
from umwayi import goallog
from umwayi import goalrun as gr
from umwayi import goalstate as gs

T1 = "T-01"
PLANTED = "PLANTEDWORD-never-recorded"
STATUS_REL = "docs-parts/status-log/G-0001-T-01.md"
LIMITS_REL = "docs-parts/known-limits/G-0001-T-01.md"
BAD_STATUS = f"date: 2026-11-13\npr: none\nwhat: {PLANTED} | more\ntests: {PLANTED}\n\n{PLANTED}\n"
BAD_LIMITS = f"section: {PLANTED}\ntitle: {PLANTED}\n"
GOOD_LIMITS = "section: A section\ntitle: A title\n\nThe body.\n"


def message(reader, text):
    """What the checker itself says about `text`."""
    try:
        reader("G-0001-T-01.md", text.encode("utf-8"))
    except goaldocs.PartError as e:
        return str(e)
    raise AssertionError("the part is valid")


STATUS_LINE = f"{STATUS_REL}: {message(goaldocs.read_status_part, BAD_STATUS)}"
LIMITS_LINE = f"{LIMITS_REL}: {message(goaldocs.read_limits_part, BAD_LIMITS)}"


class Case(FixCase):
    def invalid(self, status=rs.STATUS_PART, extra=()):
        goal = self.approved(n=1)
        # G-0587: umwayi writes a missing or invalid status part itself, so these tests stop that write to reach the failure
        with mock.patch("umwayi.goalcommit.write_status_part", lambda *a: False):
            out = self.run_task(goal, T1, [{"steps": rs.builder_steps(status=status, extra=extra), "spend": 2}])
        return goal, out

    def bad_status_task(self):
        goal, out = self.invalid(status=BAD_STATUS)
        self.assertEqual(out.word, "status_file_invalid")
        return goal

    def bad_limits_task(self):
        goal, out = self.invalid(extra=[{"write": LIMITS_REL, "text": BAD_LIMITS}])
        self.assertEqual(out.word, "limits_file_invalid")
        return goal

    def errors(self, goal):
        return [e["data"]["error"] for e in self.events(goal) if e["kind"] == "state" and "error" in e["data"]]

    def read(self, goal):
        said, warned = [], []
        ctx = gl.Ctx(self.root, int(self.clock()), said.append, warned.append, tty=lambda: False)
        self.assertEqual(gl.fix(ctx, goal, T1), 0, warned)
        return said

    def run_cmd(self, goal):
        """`goal fix --run` and the prompt its builder was given."""
        self.make_env([])
        said, warned, prompts = [], [], []
        real = gr.fix_builder_prompt

        def spy(*a, **k):
            prompts.append(real(*a, **k))
            return prompts[-1]

        scripts = [{"steps": fix_builder(1), "spend": 1}, {"steps": rs.tester_steps(("fail",)), "spend": 1}]
        self.make_env(scripts)
        ctx = gl.Ctx(self.root, int(self.clock()), said.append, warned.append, tty=lambda: False, gate=self.env.gate,
                     env_kw=dict(clock=self.clock, mono=self.clock, sleep=self.sleep, spawn=self.children.spawn,
                                 busy_wait=1.0))
        with mock.patch.object(gl, "_guard", lambda c: None), mock.patch.object(gr, "fix_builder_prompt", spy):
            self.assertEqual(gl.fix_run(ctx, goal, T1), 0, warned)
        self.assertEqual(len(prompts), 1)
        return prompts[0]


def failure_lines(lines):
    return [line for line in lines if line.startswith("Failure")]


class RecordTests(Case):
    def test_a_status_file_invalid_run_records_the_checker_error_line(self):
        goal = self.bad_status_task()
        self.assertEqual(self.errors(goal), [STATUS_LINE])
        self.assertIn("has a pipe in what", STATUS_LINE)

    def test_a_limits_file_invalid_run_records_the_checker_error_line(self):
        goal = self.bad_limits_task()
        self.assertEqual(self.errors(goal), [LIMITS_LINE])
        self.assertIn("has no body", LIMITS_LINE)


class MissingTests(Case):
    def test_a_missing_status_part_records_a_line_and_the_fix_prompt_shows_it(self):
        goal, out = self.invalid(status=None)
        self.assertEqual(out.word, "status_file_missing")
        line = f"{STATUS_REL}: is not there"
        self.assertEqual(self.errors(goal), [line])
        self.assertEqual(failure_lines(self.run_cmd(goal).splitlines()), [f"Failure: {line}"])


class ShowTests(Case):
    def test_fix_read_prints_the_failure_line(self):
        goal = self.bad_status_task()
        self.assertEqual(failure_lines(self.read(goal)), [f"Failure: {STATUS_LINE}"])

    def test_fix_read_prints_the_failure_line_of_a_limits_part(self):
        goal = self.bad_limits_task()
        self.assertEqual(failure_lines(self.read(goal)), [f"Failure: {LIMITS_LINE}"])

    def test_the_builder_prompt_of_fix_run_holds_the_failure_line(self):
        goal = self.bad_status_task()
        prompt = self.run_cmd(goal)
        self.assertEqual(failure_lines(prompt.splitlines()), [f"Failure: {STATUS_LINE}"])

    def test_a_later_failure_of_another_kind_shows_no_failure_line(self):
        goal = self.invalid(extra=[{"write": LIMITS_REL, "text": BAD_LIMITS}])[0]
        self.make_env([{"steps": fix_builder(1, extra=[{"write": LIMITS_REL, "text": GOOD_LIMITS}]), "spend": 1},
                       {"steps": rs.tester_steps(("fail",)), "spend": 1}])
        self.assertEqual(gr.run_fix_try(self.env, goal, T1).word, "check_failed")
        self.assertEqual(failure_lines(self.read(goal)), [])


class NoErrorTests(Case):
    def test_a_task_with_no_checker_error_gets_no_failure_line(self):
        goal = self.failed_task()
        self.assertEqual(self.errors(goal), [])
        self.assertEqual(failure_lines(self.read(goal)), [])
        self.assertEqual(failure_lines(self.run_cmd(goal).splitlines()), [])

    def test_a_state_event_without_the_new_key_still_reads_as_valid(self):
        data = {"from": "running", "to": "failed", "reason": "tests", "recovered": False}
        line = goallog.make_line(1, "2026-11-13T10:00:00Z", "state", data)
        events, skipped = goallog.read(line)
        self.assertEqual((len(events), skipped), (1, []))
        self.assertTrue(goallog.valid_event(events[0]))
        self.assertIsNone(gf.last_failure(events))

    def test_the_new_key_takes_only_an_error_line_and_only_on_a_state_event(self):
        data = {"from": "running", "to": "failed", "reason": "tests", "recovered": False}
        for bad in (PLANTED, "", 1, STATUS_LINE + "\nNonce: x"):
            with self.assertRaises(ValueError):
                goallog.make_line(1, "2026-11-13T10:00:00Z", "state", dict(data, error=bad))
        with self.assertRaises(ValueError):
            goallog.make_line(1, "2026-11-13T10:00:00Z", "stopped", {"reason": "kill", "error": STATUS_LINE})


class NoPartTextTests(Case):
    def check(self, goal):
        recorded = self.errors(goal)
        shown = failure_lines(self.read(goal))
        shown += failure_lines(self.run_cmd(goal).splitlines())
        self.assertEqual((len(recorded), len(shown)), (1, 2))
        for line in recorded + shown:
            self.assertNotIn(PLANTED, line)
        self.assertNotIn(PLANTED.encode("utf-8"), gs.events_path(self.root, goal, T1).read_bytes())

    def test_the_status_part_text_is_never_in_the_lines(self):
        self.check(self.bad_status_task())

    def test_the_limits_part_text_is_never_in_the_lines(self):
        self.check(self.bad_limits_task())


if __name__ == "__main__":
    unittest.main()
