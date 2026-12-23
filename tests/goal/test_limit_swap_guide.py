"""G-0532 (owner, 2026-12-23: when one CLI reaches its usage limit the others go on with the work from the saved code map and the notes,
and nothing is lost): the planning guide and the guide's check run are swapped at their usage limit like a builder or a tester
(G-0531), and a Claude Code limit is written into the record that every role draw reads. Fakes only: a real git root, the fake agent as
a child process, the real scribe and code map."""
import os
import time
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from tests.goal.test_limit_swap import AGENTS_MORE, LIMITS, limited
from umwayi import goalfix as gf
from umwayi import goallog, goalstate as gs, logbook, roleseats, usagepause


class GuideSwapCase(cs.CmdCase):
    def setUp(self):
        super().setUp()
        text = (self.root / "agents.yaml").read_text(encoding="utf-8")
        (self.root / "agents.yaml").write_text(text + AGENTS_MORE.replace("{work}", str(self.work)), encoding="utf-8")
        rs.git(self.root, "add", "agents.yaml")
        rs.git(self.root, "commit", "-q", "-m", "more agents")
        for p in (mock.patch.dict(os.environ, {"UMWAYI_SEATS": "1"}), mock.patch("umwayi.datarule.reads_user_text", return_value=True),
                  mock.patch.object(usagepause, "PAUSE_S", 7)):
            p.start()
            self.addCleanup(p.stop)
        self.second_prompt = self.root.parent / "prompt-second-guide.txt"

    def started(self):
        return [c[0][5] for c in self.children.calls]

    def pauses(self):
        return [e.added for e in logbook.read_checked(self.root) if e.source == usagepause.SOURCE]

    def plan_start(self, scripts, guide="claude-guide"):
        code = self.call("start", cs.GOAL_TEXT, guide, 20, scripts=scripts)
        return code, gs.list_goals(self.root)[-1]


class PlanningGuideLimitTests(GuideSwapCase):
    def test_the_second_guide_gets_the_same_prompt_and_the_handover_and_the_goal_is_planned(self):
        first = limited(LIMITS["claude-code"], steps=[{"print": "first guide read umwayi/notes.md and began the plan"}])
        second = {"steps": [{"prompt_to": str(self.second_prompt)}, cs.plan_line(tasks=1)], "spend": 3}
        code, goal = self.plan_start([first, second])
        self.assertEqual(code, 0, self.err)
        self.assertEqual(self.started(), ["claude-guide", "oc-build"])  # another platform, at once
        g = gs.read_goal(self.root, goal)
        self.assertIsNotNone(g["plan"])
        self.assertFalse(g["refused"])
        self.assertEqual(self.pauses(), [])  # nothing waited for the first guide
        prompt = self.second_prompt.read_text(encoding="utf-8")
        self.assertIn(cs.GOAL_TEXT, prompt)  # the same planning prompt
        self.assertIn("UMWAYI-PLAN", prompt)
        self.assertIn("HAND OVER of the planning run of goal %s" % goal, prompt)
        self.assertIn("first guide read umwayi/notes.md", prompt)  # what the first guide printed before its limit
        self.assertIn("## Code map slice", prompt)
        self.assertTrue(any(l.startswith("Limit swap:") for l in self.out), self.out)

    def test_the_two_prompts_carry_the_same_nonce(self):
        first = limited(LIMITS["claude-code"], steps=[{"prompt_to": str(self.root.parent / "prompt-first-guide.txt")}])
        second = {"steps": [{"prompt_to": str(self.second_prompt)}, cs.plan_line(tasks=1)], "spend": 3}
        self.plan_start([first, second])
        nonce = lambda p: [l for l in p.splitlines() if l.startswith("Nonce: ")][0]
        self.assertEqual(nonce((self.root.parent / "prompt-first-guide.txt").read_text(encoding="utf-8")),
                         nonce(self.second_prompt.read_text(encoding="utf-8")))

    def test_the_limited_guide_is_out_as_a_guide_and_in_every_role_until_the_return_time_its_message_named(self):
        epoch = int(self.clock()) + 3 * 3600
        first = limited(f"Claude AI usage limit reached|{epoch}")
        self.plan_start([first, {"steps": [cs.plan_line(tasks=1)], "spend": 3}])
        self.assertEqual(roleseats.read_until(self.root, roleseats.GUIDE_OUT_FILE, "names").get("claude-guide"), epoch)
        self.assertEqual(roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names").get("claude-guide"), epoch)
        self.assertIn("claude-guide", roleseats.out_today(self.root, now=epoch - 60))  # every role draw skips it until then
        self.assertIn("claude-guide", roleseats.guides_blocked(self.root, now=epoch - 60))
        self.assertNotIn("claude-guide", roleseats.guides_blocked(self.root, now=epoch + 60))

    def test_a_proven_guide_is_drawn_and_the_limited_one_is_never_asked_again(self):
        first = limited(LIMITS["claude-code"])
        second = {"steps": [cs.plan_line(tasks=1)], "spend": 3}
        self.plan_start([first, second])
        self.assertEqual(self.started().count("claude-guide"), 1)

    def test_no_round_is_counted_for_a_limit(self):
        for platform in ("claude-code", "muse", "opencode", "codex"):
            self.assertTrue(roleseats.round_free(platform, "usagelimit"), platform)
        self.assertFalse(roleseats.round_free("claude-code", "unclear"))
        self.assertIsNone(roleseats.mark_guide_out(self.root, "claude-guide", "usagelimit"))  # its own mark keeps the return time

    def test_with_no_other_guide_the_old_pause_follows(self):
        roleseats.mark_out(self.root, "oc-build", until=int(time.time()) + 7200)
        first = limited(LIMITS["claude-code"])
        code, goal = self.plan_start([first, {"steps": [cs.plan_line(tasks=1)], "spend": 3}])
        self.assertEqual(code, 0, self.err)
        self.assertEqual(len(self.pauses()), 1)
        self.assertEqual(self.started(), ["claude-guide", "claude-guide"])

    def test_a_plan_that_ends_at_the_limit_with_no_guide_left_is_refused_with_the_limit_word_and_uses_no_round(self):
        roleseats.mark_out(self.root, "oc-build", until=int(time.time()) + 7200)
        with mock.patch.object(usagepause, "MAX_PAUSES", 0):
            code, goal = self.plan_start([limited(LIMITS["claude-code"])])
        self.assertNotEqual(code, 0)
        self.assertEqual(gs.read_goal(self.root, goal)["refused"], "usagelimit")

    def test_without_the_seats_word_the_old_pause_follows(self):
        with mock.patch.dict(os.environ, {"UMWAYI_SEATS": "0"}):
            code, goal = self.plan_start([limited(LIMITS["claude-code"]), {"steps": [cs.plan_line(tasks=1)], "spend": 3}])
        self.assertEqual(len(self.pauses()), 1)
        self.assertEqual(self.started(), ["claude-guide", "claude-guide"])


class CheckRoleLimitTests(GuideSwapCase):
    def test_the_check_run_at_its_limit_goes_to_another_guide_with_the_same_brief_and_the_handover(self):
        goal = self.g_approved(1)
        b, t, c = self.good_scripts()
        second = {"steps": [{"prompt_to": str(self.second_prompt)}] + rs.check_steps(), "spend": 3}
        out = self.run_one(goal, [b, t, limited(LIMITS["claude-code"], steps=[{"print": "guide began to read the diff"}]), second])
        self.assertEqual(out.exit, 0, self.out)
        self.assertEqual(self.task_state(goal), ("in review", "checked"))
        self.assertEqual(self.started()[2:4], ["claude-guide", "oc-build"])
        self.assertEqual(self.pauses(), [])
        self.assertEqual(gf.try_results(goallog.read(gs.events_path(self.root, goal, "T-01").read_bytes())[0]), [])
        prompt = self.second_prompt.read_text(encoding="utf-8")
        self.assertIn("UMWAYI-CHECK", prompt)  # the same check brief
        self.assertIn("HAND OVER of the check run of goal %s" % goal, prompt)
        self.assertIn("guide began to read the diff", prompt)
        self.assertIn("## Notes", prompt)  # the builder's notes of the scribe
        self.assertIn("claude-guide", roleseats.read_until(self.root, roleseats.GUIDE_OUT_FILE, "names"))

    def run_one(self, goal, scripts):
        from umwayi import goalrun as gr
        self.make_env(scripts, gate=self.gate)
        return gr.run_task(self.env, goal, "T-01")

    def task_state(self, goal):
        t = gs.read_task(self.root, goal, "T-01")
        return t["state"], t["reason"]


if __name__ == "__main__":
    unittest.main()
