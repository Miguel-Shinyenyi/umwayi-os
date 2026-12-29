"""Q-1912 (Q-1864 second half): a task's builder, tester and guide are drawn again when the task starts. The plan was approved with the
roles drawn for it, hours before; the drawn helper may be out by the start. Fakes only: no helper, no network, no subprocess."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from umwayi import goalrun as gr, roleseats

NOW = 1_800_000_000


def row(name, platform, writes=True):
    return NS(name=name, platform=platform, writes=writes)


class StartDraw(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.said = []
        self.rows = [row("u-drawn", "codex"), row("u-next", "opencode"), row("u-tester", "vibe", False), row("u-guide", "claude-code", False), row("u-kiro", "kiro", False)]
        getattr(gr, "_SAID_START", set()).clear()

    def stub(self, **kw):
        base = dict(root=self.root, goal="G-M0207", task="T-01", say=self.said.append, env=NS(now=lambda: NOW), canon=lambda n: n,
                    g={"builder": "u-drawn", "tester": "u-tester", "guide": "u-guide"}, packet=NS(size=2),
                    agent_of=lambda role: "u-drawn", START_REDRAW=True)
        base.update(kw)
        return NS(**base)

    def go(self, role, name, ready, **kw):
        stub = self.stub(**kw)
        with mock.patch.object(gr.agents, "load", return_value=self.rows), \
                mock.patch.object(gr, "_goal_judge_names", return_value=[]), \
                mock.patch.object(roleseats, "eligible", return_value=ready), \
                mock.patch("umwayi.datarule.reads_user_text", return_value=True), \
                mock.patch.object(roleseats, "timeout_low", return_value=[]), \
                mock.patch.object(roleseats, "lru", side_effect=lambda root, kind, names, helper_of: list(names)):
            return gr._Run.redraw_at_start(stub, role, name), stub

    def test_a_drawn_builder_that_is_not_free_at_the_start_is_drawn_again(self):
        got, stub = self.go("builder", "u-drawn", ["u-next"])
        self.assertEqual(got, "u-next")
        self.assertEqual(stub.__dict__["_limit_agents"]["builder"], "u-next")
        self.assertTrue(stub.__dict__["_seat_changed"])
        self.assertEqual(len(self.said), 1)
        self.assertIn("Draw at start: the builder of goal G-M0207 task T-01 is u-next", self.said[0])
        self.assertIn("(u-drawn)", self.said[0])

    def test_a_drawn_builder_that_is_still_free_keeps_its_seat_and_says_nothing(self):
        got, stub = self.go("builder", "u-drawn", ["u-drawn", "u-next"])
        self.assertEqual(got, "u-drawn")
        self.assertEqual(self.said, [])
        self.assertNotIn("_limit_agents", stub.__dict__)

    def test_the_drawn_seat_is_the_fallback_when_nobody_else_is_free(self):
        got, _stub = self.go("builder", "u-drawn", [])
        self.assertEqual(got, "u-drawn")
        self.assertEqual(self.said, [])

    def test_the_line_is_said_once_per_task_and_role(self):
        self.go("builder", "u-drawn", ["u-next"])
        self.go("builder", "u-drawn", ["u-next"])
        self.assertEqual(len(self.said), 1)

    def test_a_tester_is_never_the_builder(self):
        got, _s = self.go("tester", "u-tester", ["u-drawn", "u-next"], agent_of=lambda role: "u-drawn")
        self.assertEqual(got, "u-next")

    def test_a_guide_that_is_not_free_is_drawn_again(self):
        got, stub = self.go("check", "u-guide", ["u-next"])
        self.assertEqual(got, "u-next")
        self.assertEqual(stub.__dict__["_limit_agents"]["check"], "u-next")

    def test_an_agent_named_by_hand_outside_the_pool_is_not_drawn_again(self):
        got, _s = self.go("tester", "u-kiro", ["u-next"], g={"builder": "u-drawn", "tester": "u-kiro", "guide": "u-guide"})
        self.assertEqual(got, "u-kiro")

    def test_a_fix_try_does_not_redraw(self):
        got, _s = self.go("builder", "u-drawn", ["u-next"], START_REDRAW=False)
        self.assertEqual(got, "u-drawn")
        self.assertEqual(self.said, [])

    def test_a_switched_off_cli_is_found_with_the_real_eligible_list(self):  # the old redraw read only `draw_gone`, which does not hold this
        rows = [NS(name="u-drawn", platform="codex", provider=None, writes=True, read_only=False, aliases=(), models=(), model="m", kinds=None,
                   timeout_minutes=120),
                NS(name="u-next", platform="opencode", provider=None, writes=True, read_only=False, aliases=(), models=(), model="m", kinds=None,
                   timeout_minutes=120)]
        stub = self.stub()
        with mock.patch.object(gr.agents, "load", return_value=rows), \
                mock.patch("umwayi.agents.load", return_value=rows), \
                mock.patch.dict("os.environ", {"UMWAYI_CLI_CODEX": "0"}), \
                mock.patch.object(gr, "_goal_judge_names", return_value=[]), \
                mock.patch("umwayi.datarule.reads_user_text", return_value=True), \
                mock.patch.object(roleseats, "lru", side_effect=lambda root, kind, names, helper_of: list(names)):
            got = gr._Run.redraw_benched(stub, "builder", "u-drawn")
            self.assertEqual(got, "u-drawn", "the old start does not find a switched off CLI")
            got = gr._Run.redraw_at_start(stub, "builder", "u-drawn")
        self.assertEqual(got, "u-next")


if __name__ == "__main__":
    unittest.main()
