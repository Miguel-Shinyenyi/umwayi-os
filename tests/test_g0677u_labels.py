"""G-0677u: honest labels and quieter draw lines (Modal run e2e32), and the aging rule of the builder draw. Fakes only, no network."""
from __future__ import annotations

import re
import io
import json
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from deploy import container, driver, imagecmds, judgelog, panelstep, shadow
from umwayi import agentresults, headroom, roleseats, rolerotation


def _root():
    d = tempfile.TemporaryDirectory()
    return d, Path(d.name)


class SeatLabels(unittest.TestCase):
    def setUp(self):
        shadow._SEAT_SAID.clear()

    def test_a_slow_start_keeps_its_true_word_in_the_seat_line(self):
        d, root = _root()
        with d:
            until = int(time.time()) + 3600
            roleseats.set_mark(root, roleseats.LIMIT_FILE, "names", "u-agy", until)  # a slow start is written to the usage limit file
            roleseats.set_mark(root, judgelog.SLOW_FILE, "names", "u-agy", until)
            self.assertEqual(shadow.seat_words(root, ["u-agy", "u-droid"], set(), set(), {"u-agy"}, set()), {"u-agy": "slow_start"})
            roleseats.set_mark(root, roleseats.LIMIT_FILE, "names", "u-droid", until)  # a real usage limit stays one
            got = shadow.seat_words(root, ["u-agy", "u-droid"], set(), set(), {"u-agy", "u-droid"}, set())
            self.assertEqual(got, {"u-agy": "slow_start", "u-droid": "usage_limit"})

    def test_the_revote_line_of_a_slow_start_is_not_a_usage_limit(self):
        d, root = _root()
        with d:
            until = int(time.time()) + 3600
            roleseats.set_mark(root, roleseats.LIMIT_FILE, "names", "u-agy", until)
            roleseats.set_mark(root, judgelog.SLOW_FILE, "names", "u-agy", until)
            line = panelstep._revote_line(root, "u-agy", "u-x", "silent")
            self.assertIn("slow_start", line)
            self.assertNotIn("usage limit", line)

    def test_the_exit_code_of_the_helper_is_named_once(self):
        d, root = _root()
        with d:
            self.assertTrue(roleseats.mark_not_ready(root, "u-codex", "exit_2", code=3))
            self.assertEqual(roleseats.exit_codes(root), {"u-codex": 3})
            buf = io.StringIO()
            with redirect_stdout(buf):
                shadow._say_not_drawn(root, ["u-codex"], set(), set(), set(), set())
            self.assertEqual(re.sub(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ ", "", buf.getvalue()), "Panel seat: u-codex not drawn: exit_2 (the helper exited with code 3).\n")  # G-0681d on purpose: the default say puts the time in front

    def test_a_mark_without_a_code_keeps_the_plain_word(self):
        d, root = _root()
        with d:
            roleseats.mark_not_ready(root, "u-codex", "exit_2")
            buf = io.StringIO()
            with redirect_stdout(buf):
                shadow._say_not_drawn(root, ["u-codex"], set(), set(), set(), set())
            self.assertEqual(re.sub(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ ", "", buf.getvalue()), "Panel seat: u-codex not drawn: exit_2.\n")  # G-0681d on purpose

    def test_the_seat_block_is_said_once_per_slice_unless_the_state_changes(self):
        d, root = _root()
        with d:
            slice_file = root / agentresults.SLICE_FILE
            slice_file.parent.mkdir(parents=True, exist_ok=True)
            slice_file.write_text(json.dumps({"slice": "A"}), encoding="utf-8")
            roleseats.mark_not_ready(root, "u-vibe", "exit_2")
            lines = []
            with mock.patch.object(shadow, "SAY", lines.append):
                for _pass in range(3):  # each pass is another process in a real slice: the in process memory is empty
                    shadow._SEAT_SAID.clear()
                    shadow._say_not_drawn(root, ["u-vibe"], set(), set(), set(), set())
                self.assertEqual(lines, ["Panel seat: u-vibe not drawn: exit_2."])
                shadow._SEAT_SAID.clear()
                roleseats.mark_ready(root, "u-vibe")
                shadow._say_not_drawn(root, ["u-vibe"], set(), set(), {"u-vibe"}, set())  # the word changed: said again
                self.assertEqual(len(lines), 2)
                slice_file.write_text(json.dumps({"slice": "B"}), encoding="utf-8")  # a new slice says it again
                shadow._SEAT_SAID.clear()
                shadow._say_not_drawn(root, ["u-vibe"], set(), set(), {"u-vibe"}, set())
                self.assertEqual(len(lines), 3)


class DrawLines(unittest.TestCase):
    def test_one_line_for_every_reason_with_the_names_grouped(self):
        d, root = _root()
        with d:
            for n in ("u-droid-build", "u-cursor-build", "u-grok-build"):
                roleseats.mark_not_ready(root, n, "usage_limit", now=time.time())
            roleseats.mark_not_ready(root, "u-codex", "exit_2")
            names = ["u-droid-build", "u-cursor-build", "u-grok-build", "u-codex", "u-ok", "u-droid-build"]
            got = roleseats.skip_lines(root, names, environ={})
            self.assertEqual(got, ["Draw: u-droid-build, u-cursor-build, u-grok-build skipped: usage limit reached",
                                   "Draw: u-codex skipped: its last run ended with an exit code"])
            later = time.time() + roleseats.COOL_S + 60  # the cool window has passed: the marks end and the same names are drawn again
            self.assertEqual(roleseats.skip_lines(root, names, later, environ={}, once=False), [])

    def test_a_line_said_is_not_said_again_in_the_slice(self):
        d, root = _root()
        with d:
            roleseats._SKIP_SAID.clear()
            roleseats.mark_not_ready(root, "u-codex", "exit_2")
            first = roleseats.skip_lines(root, ["u-codex"], environ={}, once=True)
            second = roleseats.skip_lines(root, ["u-codex"], environ={}, once=True)
            self.assertEqual((len(first), second), (1, []))

    def test_the_timeout_skip_says_whose_timeout_is_short(self):
        agent = mock.Mock(timeout_minutes=10, aliases=(), writes=True, read_only=False, platform="claude-code")
        agent.name = "b1"
        good = mock.Mock(timeout_minutes=90, aliases=(), writes=True, read_only=False, platform="claude-code")
        good.name = "good"
        panelstep._FIT_SAID.clear()
        said = []
        with mock.patch("umwayi.agents.load", return_value=[agent, good]):
            panelstep._fit_timeout("/x", ("b1", "good"), 90, said.append)
        self.assertEqual(said, ["Draw: skipped 1 builders: their timeout is under the 90 min this goal needs (b1)"])


class Aging(unittest.TestCase):
    PLAT = {"x": "copilot", "a": "claude-code", "b": "opencode", "c": "codex"}

    def runs(self, root, helper, n):
        for _ in range(n):
            headroom.note_run(root, helper)

    def test_a_busy_helper_that_waited_long_is_drawn_first(self):
        d, root = _root()
        with d:
            self.runs(root, "copilot", 30)  # the most used helper, kept last by the reserve rule
            self.runs(root, "claude-code", 12)  # its guide and judge runs keep its rate high
            self.runs(root, "opencode", 1)
            self.runs(root, "codex", 1)
            rolerotation.mark_used(root, "builder", ["claude-code"])  # it held a builder seat once
            rolerotation.mark_used(root, "builder", ["opencode"] * 2 + ["codex"] * 2)
            plat = self.PLAT.get
            before = roleseats.lru(root, "builder", ["x", "a", "b", "c"], plat)
            self.assertEqual(before[-2], "a")  # lag 4: not yet
            rolerotation.mark_used(root, "builder", ["opencode", "codex"])
            after = roleseats.lru(root, "builder", ["x", "a", "b", "c"], plat)
            self.assertEqual(after[0], "a")  # lag 6: aging puts it first
            self.assertEqual(after[-1], "x")  # the reserve rule still keeps the most used helper last
            lines = []
            panelstep._say_aged(root, "builder", after, plat, lines.append)
            self.assertEqual(len(lines), 1)
            self.assertIn("claude-code goes first", lines[0])
            panelstep._say_aged(root, "builder", after, plat, lines.append)
            self.assertEqual(len(lines), 1)  # once per helper and kind in a slice

    def test_a_helper_never_seated_is_not_aged(self):
        d, root = _root()
        with d:
            rolerotation.mark_used(root, "builder", ["opencode"] * 9)
            self.assertEqual(roleseats.aged(root, "builder", ["claude-code", "opencode"]), [])


class Versions(unittest.TestCase):
    def test_cursor_grok_and_hermes_are_listed(self):
        paths = {"claude": "/b/claude", "agent": "/b/agent", "hermes": "/b/hermes"}
        got = container.helper_versions(paths.get, lambda path: "1.2.3")
        self.assertEqual(got, {"claude": "1.2.3", "cursor": "1.2.3", "hermes": "1.2.3"})
        self.assertEqual(container.versions_text(got, imagecmds.ALWAYS_LISTED), "claude 1.2.3, cursor 1.2.3, grok not found, hermes 1.2.3")
        self.assertEqual(container.versions_text({"claude": "1.2.3"}), "claude 1.2.3")  # the plain call is as it was


class Results(unittest.TestCase):
    def test_every_role_run_counts_under_its_agent(self):
        d, root = _root()
        with d:
            agentresults.record(root, "u-vibe", "judge", "ok", 5, slice_stamp="S")
            agentresults.record(root, "u-vibe", "tester", "ok", 7, slice_stamp="S")
            agentresults.record(root, "u-vibe", "tester", "unclear", 7, amend=True, slice_stamp="S")
            tab = agentresults.table(agentresults.read(root, "S"), [("u-vibe", "vibe")])
            row = tab["rows"][0]
            self.assertEqual((row["runs"], row["roles"], row["ok"], row["fail"]), (2, ["judge", "tester"], 1, {"unclear": 1}))


class PanelTags(unittest.TestCase):
    def test_post_loop_panel_lines_carry_the_project_tag_and_the_seat_lines_too(self):
        said = []
        me = mock.MagicMock()
        me.out = said.append
        me.p.id = "self"

        def body(*_a):
            me.out("Panel steps: after the loop")
            me.out("Slice: loop 1 s")
            shadow.SAY("Panel seat: u-vibe not drawn: exit_2.")

        me._panel_steps.side_effect = body
        before = shadow.SAY
        driver.Driver.panel_steps(me, 1, 0, 0)
        self.assertEqual(said, ["[self] Panel steps: after the loop", "Slice: loop 1 s", "[self] Panel seat: u-vibe not drawn: exit_2."])
        self.assertIs(shadow.SAY, before)


if __name__ == "__main__":
    unittest.main()
