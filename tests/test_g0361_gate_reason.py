"""G-0361: a refused gate names its reason before `agent_cannot_be_gated`. Fakes only: no helper, no network.

The Modal slice of 2026-12-19 said only `the planning run of goal G-M0001 did not start (agent_cannot_be_gated)`. The owner
could not tell which of the gate checks failed. The exit and the cause stay as they were; one `Gate:` line comes first."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from umwayi import agents, goalrun  # noqa: E402
from umwayi.errors import ConfigError, UsageError  # noqa: E402


class Refused(Exception):
    pass


def fake_run(gate):
    said, causes = [], []

    def finish(cause):
        causes.append(cause)
        raise Refused(cause)

    run = SimpleNamespace(root="/nowhere", env=SimpleNamespace(gate=gate), say=said.append, finish=finish)
    run.said, run.causes = said, causes
    return run


def step_gate(run, agent="u-guide2"):
    try:
        goalrun._Run.step_gate(run, agent)
    except Refused:
        pass
    return run


class GateReasonTests(unittest.TestCase):
    def test_a_failed_check_is_named_with_its_detail(self):
        lines = ["Agent u-guide2: claude-code", "ok: command: claude found", "no: login: not signed in",
                 "not run: hook script: not run", "Not gated: agent u-guide2 would be refused (exit 2)."]
        run = step_gate(fake_run(lambda root, name, workdir=None: agents.Result(2, lines)))
        self.assertEqual(run.said, ['Gate: agent u-guide2 refused at check "login": not signed in'])
        self.assertEqual(run.causes, ["agent_cannot_be_gated"])

    def test_a_result_with_no_failed_line_gives_the_code_and_the_command(self):
        run = step_gate(fake_run(lambda root, name, workdir=None: agents.Result(64, ["agent check --workdir is not available"])))
        self.assertEqual(run.said, ["Gate: agent u-guide2 refused (code 64); run umwayi agent check u-guide2 for the failed check"])
        self.assertEqual(run.causes, ["agent_cannot_be_gated"])

    def test_a_gate_that_raises_a_config_error_names_it(self):
        def gate(root, name, workdir=None):
            raise ConfigError("agents.yaml line 4: workdir must be an existing folder\nsecond line")
        run = step_gate(fake_run(gate))
        self.assertEqual(run.said, ["Gate: u-guide2 could not be checked: agents.yaml line 4: workdir must be an existing folder"])
        self.assertEqual(run.causes, ["agent_cannot_be_gated"])

    def test_an_unknown_agent_in_platform_of_names_it(self):
        run = fake_run(None)
        run.root = "/nowhere/never"
        try:
            goalrun._Run.platform_of(run, "u-nobody")
        except Refused:
            pass
        self.assertEqual(len(run.said), 1)
        self.assertTrue(run.said[0].startswith("Gate: agent u-nobody is not in agents.yaml or the file cannot be read: "))
        self.assertEqual(run.causes, ["agent_cannot_be_gated"])

    def test_a_passing_gate_says_nothing_and_does_not_finish(self):
        run = step_gate(fake_run(lambda root, name, workdir=None: agents.Result(0, ["Gated."])))
        self.assertEqual((run.said, run.causes), ([], []))

    def test_the_detail_is_scrubbed_and_short(self):
        key = "sk" + "-" + "a1b2c3d4e5f6a7b8c9d0e1f2a3b4"  # built so no key shaped literal is in the file
        detail = f"token {key} and mail someone@example.test " + "x" * 400
        run = step_gate(fake_run(lambda root, name, workdir=None: agents.Result(2, [f"no: login: {detail}"])))
        line = run.said[0]
        self.assertNotIn(key, line)
        self.assertNotIn("someone@example.test", line)
        self.assertEqual(len(line.split('": ', 1)[1]), goalrun.GATE_TEXT_MAX)  # G-0342 point 3: the exact cut, no slack

    def test_a_usage_error_is_scrubbed_too(self):
        key = "sk" + "-" + "a1b2c3d4e5f6a7b8c9d0e1f2a3b4"

        def gate(root, name, workdir=None):
            raise UsageError(f"bad value {key}")
        run = step_gate(fake_run(gate))
        self.assertNotIn(key, run.said[0])


if __name__ == "__main__":
    unittest.main()
