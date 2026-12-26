"""G-0601 (Q-1295): the slice start prints one Sign-in check line for every working CLI, using the real probe of deploy/signin_assist.py for the
CLIs the status commands did not answer. Fakes only: no CLI is run."""
import subprocess
import tempfile
import types
import unittest
from pathlib import Path

from deploy import container, signin_assist
from umwayi import roleseats


def agent(name, platform, provider=None):
    return types.SimpleNamespace(name=name, platform=platform, provider=provider)


AGENTS = [agent("c-a", "claude-code"), agent("x-a", "codex"), agent("v-a", "vibe"), agent("g-a", "grok"), agent("b-a", "opencode", "amazon-bedrock"),
          agent("m-a", "muse")]


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0601-")
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name
        self.root = str(Path(self.home) / "root")
        Path(self.root).mkdir()
        self.project = types.SimpleNamespace(id="toy", user="umwayi-toy", home=self.home, enabled=True, owner=None)
        self.out = []
        self.asked = []

    def marks(self, states, probe, environ=None, **kw):
        return container.signin_marks(self.project, states, self.out.append, load=lambda: AGENTS, probe=probe, environ=environ or {}, now=1000, **kw)

    def probe(self, answers):
        def one(cli):
            self.asked.append(cli)
            return answers.get(cli)
        return one


class ProbeTests(Fixture):
    def test_every_working_cli_gets_a_line_and_a_failed_probe_marks_it(self):
        marked = self.marks({"codex": True}, self.probe({"vibe": False, "grok": True}))
        self.assertEqual(marked, ["vibe"])
        self.assertIn("project toy: Sign-in check: vibe not signed in", self.out)
        self.assertIn("project toy: Sign-in check: grok signed in", self.out)
        self.assertIn("project toy: Sign-in check: codex signed in", self.out)
        self.assertEqual(roleseats.not_ready(self.root, now=1001, home=self.home), {"v-a": "sign_in"})

    def test_probes_skip_known_states_bedrock_and_switched_off_clis(self):
        self.marks({"codex": True}, self.probe({}), environ={"UMWAYI_CLI_GROK": "0"})
        self.assertEqual(sorted(self.asked), ["claude", "muse", "vibe"])  # G-0672p: the probes run in a small pool, so the order they start in is not pinned  # codex is known, grok is off; the bedrock route is no agent of opencode here

    def test_a_probe_with_no_clear_answer_prints_not_known_and_marks_nothing(self):
        self.assertEqual(self.marks({}, self.probe({})), [])
        self.assertIn("project toy: Sign-in check: vibe not known (its status command gave no clear answer)", self.out)

    def test_a_probe_that_raises_is_not_known(self):
        def boom(cli):
            raise RuntimeError("x")
        self.assertEqual(self.marks({}, boom), [])
        self.assertTrue(any("vibe not known" in line for line in self.out))

    def test_no_probe_keeps_the_old_lines(self):
        self.marks({"codex": True}, None)
        self.assertEqual(sum("Sign-in check:" in line for line in self.out), len({a.platform for a in AGENTS if a.provider is None}) + 1)


class FactoryTests(Fixture):
    def runner(self, code, text=b"ok"):
        calls = []

        def run(argv, **kw):
            calls.append((argv, kw))
            return subprocess.CompletedProcess(argv, code, text, b"")
        return run, calls

    def test_off_outside_modal(self):
        self.assertIsNone(container.signin_probe(self.project, {}, lambda n: "/bin/" + n))

    def test_probe_runs_as_the_project_user_with_the_hard_timeout(self):
        run, calls = self.runner(0)
        probe = container.signin_probe(self.project, {"UMWAYI_PROBE": "1"}, lambda n: "/bin/" + n, runner=run)
        self.assertIs(probe("vibe"), True)
        argv, kw = calls[0]
        self.assertIn("umwayi-toy", argv)
        self.assertEqual(kw["timeout"], signin_assist.PROBE_TIMEOUT_S)
        self.assertEqual(kw["env"]["HOME"], self.home)

    def test_non_zero_exit_is_not_signed_in_and_timeout_is_not_known(self):
        run, _ = self.runner(1, b"Error: not logged in")  # G-0706g: the text must say it; a bare exit 1 is not known
        probe = container.signin_probe(self.project, {"UMWAYI_PROBE": "1"}, lambda n: "/bin/" + n, runner=run)
        self.assertIs(probe("vibe"), False)

        def slow(argv, **kw):
            raise subprocess.TimeoutExpired(argv, kw["timeout"])
        probe = container.signin_probe(self.project, {"UMWAYI_PROBE": "1"}, lambda n: "/bin/" + n, runner=slow)
        self.assertIsNone(probe("vibe"))

    def test_bedrock_and_uninstalled_are_never_run(self):
        run, calls = self.runner(0)
        probe = container.signin_probe(self.project, {"UMWAYI_PROBE": "1"}, lambda n: None, runner=run)
        self.assertIsNone(probe("bedrock-opencode"))
        self.assertIsNone(probe("vibe"))
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
