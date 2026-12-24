"""G-0543: a Grok guide that exits at once. Grok with no credit exits 1 with a 402 (agent run gives 2): that is a usage limit; a plan refused as
`builder` names the last printed line of the guide run in plain words; the refusal of an unproven guide uses no goal creation round.
Fake agents and a planted root; no helper runs."""
import re
import unittest
from pathlib import Path
from unittest import mock

from tests.test_g0524_guide_proven import plant as plant_vibe
from tests.test_panel_approves import Case
from umwayi import gapfeed, goal as gl, goalstate as gs, roleseats, routeplatform, routetable, taskqueue

REAL = ('{"type":"error","message":"Internal error: {\\n  \\"message\\": \\"API error (status 402 Payment Required): '
        'personal-team-blocked:spending-limit: You have run out of credits or need a Grok subscription. Add credits at '
        'https://grok.com/?_s=usage or upgrade at https://grok.com/supergrok.\\",\\n  \\"http_status\\": 402\\n}","cwd":"/private/var/x"}')
GROK = """  - name: u-grok
    platform: grok
    command: grok
    workdir: {work}
"""


def plant(root):
    plant_vibe(root)
    path = Path(root, "agents.yaml")
    text = path.read_text(encoding="utf-8")
    work = text.split("workdir: ")[1].split("\n")[0]
    path.write_text(text + GROK.format(work=work), encoding="utf-8")


class Pure(unittest.TestCase):
    def test_the_real_402_of_grok_is_a_usage_limit(self):
        pats = routetable.get("grok").limit_patterns
        self.assertTrue(any(re.search(p, REAL) for p in pats))
        self.assertFalse(any(re.search(p, "Error: unknown option --bogus") for p in pats))

    def test_the_headless_argv_is_unchanged(self):
        self.assertEqual(routeplatform.exec_argv("grok", "grok", "Print exactly: OK"),
                         ["grok", "--output-format", "json", "--permission-mode", "plan", "-p", "Print exactly: OK"])

    def test_last_line_words(self):
        out = gs.last_line_words(["first", REAL, ""])
        self.assertLessEqual(len(out), 120)
        self.assertIn("402 Payment Required", out)
        self.assertNotIn("http", out)
        self.assertNotIn("/", out)
        self.assertIsNone(gs.last_line_words([]))
        self.assertIsNone(gs.last_line_words(["   ", "{}"]))
        self.assertNotIn("@", gs.last_line_words(["fail for someone@example.com now"]) or "")

    def test_the_refused_words_name_the_last_line_only_when_there(self):
        g = {"refused": "builder", gs.REFUSED_EXIT_KEY: 2, gs.REFUSED_REQUESTS_KEY: 0}
        self.assertEqual(gl._refused_words(g), "builder: exit code 2, 0 requests")
        g[gs.REFUSED_LAST_KEY] = "Error: 402 Payment Required"
        self.assertEqual(gl._refused_words(g), "builder: exit code 2, 0 requests, last line: Error: 402 Payment Required")

    def test_a_bad_last_line_is_refused(self):
        for bad in ("", " x", "a/b", "x" * 121, 5):
            with self.assertRaises(gs.GoalError):
                gs._check_refused_last(bad)

    def test_the_round_is_free_for_grok_builder_and_usage_limit(self):
        self.assertTrue(roleseats.round_free("grok", "builder"))
        self.assertTrue(roleseats.round_free("grok", "usagelimit"))
        self.assertFalse(roleseats.round_free("claude-code", "builder"))


class Hook(Case):
    def test_a_guide_that_prints_one_line_and_exits_2_has_it_in_the_refusal_line(self):
        from tests.goal import cmdsupport as cs
        plant(self.root)
        from umwayi import goalrun
        with mock.patch.object(goalrun, "REDRAW_WORDS", ()):  # G-0585: a refused guide is re-drawn; here no other ready agent takes the plan, so the refusal line is the case
            code = self.call("start", cs.GOAL_TEXT, "u-grok", 20,
                             scripts=[{"steps": [{"print": "API error (status 402 Payment Required) https://x.example/a"}], "spend": 5, "exit": 2}])
        self.assertEqual(code, 2)
        line = next(x for x in self.err if x.startswith("No: the plan of goal"))
        self.assertIn("(builder: exit code 2, 0 requests, last line: API error status 402 Payment Required)", line)
        self.assertNotIn("http", line)


class Rounds(Case):
    def setUp(self):
        super().setUp()
        plant(self.root)
        Path(self.root, "main-goal.md").write_text("Make the average person an agentic engineer.\n", encoding="utf-8")
        self.said = []
        p = mock.patch.object(gapfeed, "say", self.said.append)
        p.start()
        self.addCleanup(p.stop)

    def refuse(self, guide, word, **kw):
        text = gl._next_text(gl.make_ctx(self.root, out=self.said.append))
        goal = gs.start_goal(self.root, text, guide, 20, when=self.when, now=int(self.clock()))
        gs.refuse_plan(self.root, goal, guide, word, when=self.when, now=int(self.clock()), **kw)
        return goal

    def test_a_grok_builder_refusal_with_its_last_line_uses_no_round(self):
        row = taskqueue.add(self.root, "task", "Make the thing small", "Read it.", self.when).id
        self.refuse("claude-guide", "unclear")
        goal = self.refuse("u-grok", "builder", exit_code=2, requests=0, last="Error: 402 Payment Required")
        self.assertEqual(gs.read_goal(self.root, goal)[gs.REFUSED_LAST_KEY], "Error: 402 Payment Required")
        self.assertEqual(gl._next_row(gl.make_ctx(self.root, out=self.said.append)).id, row)
        rounds = [s for s in self.said if s.startswith("Goal creation: row")]
        self.assertIn(f"Goal creation: row {row} round 2 of 6 is not counted: the plan of goal {goal} was refused by the unproven guide "
                      "u-grok (reason builder).", rounds)
        self.assertEqual(rounds[-1], f"Goal creation: row {row} round 2 of 6")

    def test_a_last_line_needs_the_builder_word(self):
        taskqueue.add(self.root, "task", "Make the thing small", "Read it.", self.when)
        with self.assertRaises(gs.GoalError):
            self.refuse("u-grok", "unclear", last="x")


if __name__ == "__main__":
    unittest.main()
