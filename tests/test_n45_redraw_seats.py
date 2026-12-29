"""N45 (guide note, row G-0423, note 5): the draw at the start of a task (`redraw_at_start`) never takes a seat that is benched, switched off by the
owner or a reader row (`read_only: true`) for a builder. Real `roleseats.eligible`, `draw_gone` and `fits` in a planted root; the agents file and the
clock are the only stand-ins. A confirm test: the code already holds all three, and these tests pin it."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from umwayi import clienable, goalrun as gr, roleseats

NOW = 1_800_000_000


def row(name, platform, provider=None, read_only=False):
    return NS(name=name, platform=platform, provider=provider, model="m", models=(), aliases=(), kinds=None, writes=not read_only, read_only=read_only,
              timeout_minutes=60, transport="cli")


DRAWN = row("u-drawn", "codex")  # the seat drawn at the approval
BENCHED = row("u-benched", "vibe")
BLOCKED = row("u-blocked", "grok")  # the owner switched this CLI off
READER = row("u-reader", "opencode", "amazon-bedrock", read_only=True)
GOOD = row("u-good", "claude-code")


class Redraw(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        self.said = []
        gr._SAID_START.clear() if hasattr(gr, "_SAID_START") else None
        roleseats.mark_out(str(self.root), "u-drawn", until=NOW + 3600, now=NOW, window=3600)
        roleseats.mark_out(str(self.root), "u-benched", until=NOW + 3600, now=NOW, window=3600)

    def go(self, rows):
        env = {clienable.env_name("grok"): "0", clienable.env_name("bedrock-opencode"): "1"}
        stub = NS(root=self.root, goal="G-M0300", task="T-01", say=self.said.append, env=NS(now=lambda: NOW), canon=lambda n: n,
                  g={"builder": "u-drawn", "tester": "x", "guide": "y"}, packet=NS(size=2), agent_of=lambda role: "u-drawn", START_REDRAW=True)
        with mock.patch.dict(os.environ, env), mock.patch.object(gr.agents, "load", return_value=rows), \
                mock.patch.object(gr, "_goal_judge_names", return_value=[]), \
                mock.patch("umwayi.datarule.reads_user_text", return_value=True):
            return gr._Run.redraw_at_start(stub, "builder", "u-drawn")

    def test_the_three_marks_are_real_in_the_eligible_list(self):
        rows = [DRAWN, BENCHED, BLOCKED, READER, GOOD]
        with mock.patch.dict(os.environ, {clienable.env_name("grok"): "0"}), mock.patch.object(gr.agents, "load", return_value=rows):
            got = roleseats.eligible(str(self.root), "builder", now=NOW)
        self.assertEqual(got, ["u-good"])

    def test_a_benched_drawn_seat_is_replaced_by_a_free_one_never_by_the_three(self):
        got = self.go([DRAWN, BENCHED, BLOCKED, READER, GOOD])
        self.assertEqual(got, "u-good")
        self.assertNotIn(got, ("u-benched", "u-blocked", "u-reader"))

    def test_with_only_the_three_the_drawn_name_stays(self):
        got = self.go([DRAWN, BENCHED, BLOCKED, READER])
        self.assertEqual(got, "u-drawn")
        self.assertEqual(self.said, [])

    def test_the_owner_switch_alone_keeps_a_blocked_seat_out(self):
        self.assertEqual(self.go([DRAWN, BLOCKED, GOOD]), "u-good")
        self.assertEqual(self.go([DRAWN, BLOCKED]), "u-drawn")

    def test_a_reader_row_is_no_builder_seat(self):
        self.assertFalse(roleseats.fits(READER, "builder"))
        self.assertTrue(roleseats.fits(READER, "tester"))
        self.assertEqual(self.go([DRAWN, READER]), "u-drawn")

    def test_a_seat_the_agent_run_rules_do_not_say_yes_to_is_not_drawn(self):
        """Q-1960 (audit 7): with a parsed agent_run rule set a free seat that has no Yes rule is left out of the redraw."""
        Path(self.root, "rules.yaml").write_text("rules:\n  - id: y\n    title: t\n    text: t\n    verdict: yes\n    matchers:\n      type: agent_run\n      agent: [u-ok]\n")
        roleseats._RULES_SEEN.clear()
        ok = row("u-ok", "claude-code")
        self.assertEqual(self.go([DRAWN, GOOD, ok]), "u-ok")
        self.assertEqual(self.go([DRAWN, GOOD]), "u-drawn")  # no seat holds a Yes: the drawn name stays, as before


if __name__ == "__main__":
    unittest.main()
