"""G-0578: the slice start sign in check marks the agents of a CLI that is not signed in (readiness record), clears the mark when it is
signed in, and never marks on a late, refused or missing answer. No model call; no output is read or printed."""
import json
import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import container
from umwayi import roleseats

SECRET = "tok-SECRET-123"


def agent(name, platform, provider=None):
    return types.SimpleNamespace(name=name, platform=platform, provider=provider)


AGENTS = [agent("grok-a", "opencode", "xai"), agent("grok-b", "opencode", "xai"), agent("codex-a", "codex"),
          agent("claude-a", "claude-code")]


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0578-")
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name
        self.root = str(Path(self.home) / "root")
        Path(self.root).mkdir()
        self.project = types.SimpleNamespace(id="toy", user="umwayi-toy", home=self.home, enabled=True, owner=None)
        self.out = []

    def marks(self, states, **kw):
        return container.signin_marks(self.project, states, self.out.append, load=lambda: AGENTS, **kw)


class MarkTests(Fixture):
    def test_not_signed_in_marks_every_agent_of_that_cli_and_prints_one_line(self):
        self.assertEqual(self.marks({"opencode": False}, now=1000), ["opencode"])
        self.assertEqual(roleseats.not_ready(self.root, now=1001, home=self.home), {"grok-a": "sign_in", "grok-b": "sign_in"})
        self.assertEqual(self.out, ["project toy: Sign-in check: claude not known (its status command gave no clear answer)", "project toy: Sign-in check: codex not known (its status command gave no clear answer)",
                                    "project toy: Sign-in check: opencode not signed in",
                                    "Sign in check: opencode is not signed in: its agents are not drawn until you sign in again"])

    def test_signed_in_clears_a_sign_in_mark_only(self):
        roleseats.mark_not_ready(self.root, "grok-a", "sign_in", now=1000, home=self.home)
        roleseats.mark_not_ready(self.root, "codex-a", "usage_limit", now=1000, home=self.home)
        self.marks({"opencode": True, "codex": True}, now=1001)
        self.assertEqual(roleseats.not_ready(self.root, now=1002, home=self.home), {"codex-a": "usage_limit"})
        self.assertEqual(self.out, ["project toy: Sign-in check: claude not known (its status command gave no clear answer)", "project toy: Sign-in check: codex signed in", "project toy: Sign-in check: opencode signed in"])

    def test_an_unknown_cli_or_no_answer_makes_no_mark(self):
        self.assertEqual(self.marks({}, now=1000), [])
        self.assertEqual(self.out, ["project toy: Sign-in check: claude not known (its status command gave no clear answer)",
                                    "project toy: Sign-in check: codex not known (its status command gave no clear answer)",
                                    "project toy: Sign-in check: opencode not known (its status command gave no clear answer)"])  # G-0585: one line per CLI that has agents
        self.assertEqual(self.marks({"nosuch": False}, now=1000), [])
        self.assertFalse((Path(self.root) / roleseats.READY_FILE).exists())

    def test_an_unreadable_agents_file_never_raises(self):
        def boom():
            raise ValueError("no file")
        self.assertEqual(container.signin_marks(self.project, {"codex": False}, self.out.append, load=boom), [])

    def test_the_record_is_handed_to_the_project_user(self):
        seen = []
        with mock.patch.object(container, "_user_ids", return_value=(1234, 1234)):
            self.marks({"codex": False}, now=1000, chown=lambda path, *ids: seen.append((path.replace(self.root, "R"), ids)))
        self.assertEqual(seen, [("R/.umwayi", (1234, 1234)), ("R/.umwayi/agents-ready.json", (1234, 1234))])


class ReportStateTests(Fixture):
    def report(self, run, env=None):
        which = lambda name: "/bin/" + name if name in ("codex", "muse", "opencode") else None  # noqa: E731
        return container.signin_report(self.project, env or {}, which, run, None)

    def test_exit_codes_become_states_and_a_cli_with_no_status_command_has_none(self):
        states = self.report(lambda argv, **kw: 1)["states"]
        self.assertEqual(states, {"codex": False, "muse": False})
        self.assertNotIn("opencode", states)
        self.assertEqual(self.report(lambda argv, **kw: 0)["states"], {"codex": True, "muse": True})

    def test_a_timed_out_check_is_left_out_so_no_mark(self):
        def late(argv, **kw):
            raise subprocess.TimeoutExpired(argv, 1)
        report = self.report(late)
        self.assertEqual(report["states"], {})
        self.assertEqual(self.marks(report["states"], now=1000), [])
        self.assertFalse((Path(self.root) / roleseats.READY_FILE).exists())

    def test_no_output_or_token_reaches_a_line_or_the_record(self):
        run = lambda argv, **kw: 1  # noqa: E731
        report = self.report(run, {"CLAUDE_CODE_OAUTH_TOKEN": SECRET})
        self.marks(report["states"], now=1000)
        text = " ".join(self.out + report["lines"]) + (Path(self.root) / roleseats.READY_FILE).read_text()
        self.assertNotIn(SECRET, text)
        self.assertEqual(set(json.loads((Path(self.root) / roleseats.READY_FILE).read_text())), {"agents"})


if __name__ == "__main__":
    unittest.main()
