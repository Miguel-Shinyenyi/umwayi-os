"""G-0619: boot advice by goal state (1i, 8g), the drain line names its loop (1f), the Blocked line names the helper (F)."""
import unittest
from unittest import mock

from deploy import boot
from umwayi import goalloop, goalstate as gs


class BootAdvice(unittest.TestCase):
    def line(self, how, what="goal G-0001 (x)"):
        return boot.skip_play_line((what, "G-0001", how))

    def test_no_plan_says_plan_it(self):
        self.assertIn("Plan it, or stop it", self.line(("no plan", "")))

    def test_plan_says_who_approves(self):
        text = self.line(("plan", ""))
        self.assertIn("waits for approval", text)
        self.assertNotIn("Plan it", text)

    def test_ask_names_the_task_and_the_answer_command(self):
        text = self.line(("ask", "T-02"))
        self.assertIn("umwayi goal answer G-0001 T-02 yes", text)
        self.assertNotIn("approve its plan", text)

    def test_failed_and_run_have_their_own_words(self):
        self.assertIn("failed", self.line(("failed", "T-01")))
        self.assertIn("ends by itself", self.line(("run", "")))

    def test_a_two_item_seen_still_reads(self):
        self.assertIn("ends by itself", boot.skip_play_line(("goal G (approved)", "G-1")))

    def test_play_state_reads_tasks(self):
        g = {"approved": True}
        with mock.patch.object(gs, "list_tasks", return_value=["T-01", "T-02"]), \
                mock.patch.object(gs, "read_task", side_effect=[{"state": "merged"}, {"state": "needs owner"}]):
            self.assertEqual(boot._play_state("/x", "G-1", g), ("ask", "T-02"))
        self.assertEqual(boot._play_state("/x", "G-1", {"plan": {}}), ("plan", ""))
        self.assertEqual(boot._play_state("/x", "G-1", {}), ("no plan", ""))


class DrainLine(unittest.TestCase):
    def say(self, loop):
        out = []
        ctx = mock.Mock(say=out.append, warn=out.append)
        env = {"UMWAYI_LOOP": loop} if loop else {}
        with mock.patch.dict("os.environ", env, clear=False):
            if not loop:
                import os
                os.environ.pop("UMWAYI_LOOP", None)
            goalloop._say_halt(ctx, (goalloop.OK, goalloop.DRAIN_LINE))
        return out[-1]

    def test_the_line_names_the_loop(self):
        self.assertIn("(SIGUSR1, loop build-2).", self.say("build-2"))
        self.assertNotEqual(self.say("build-1"), self.say("build-2"))

    def test_without_a_loop_name_the_line_is_unchanged(self):
        self.assertEqual(self.say(""), goalloop.DRAIN_LINE)


class BlockedWho(unittest.TestCase):
    B = {"rule": "none", "answer": "Ask me first", "type": "tool_edit"}

    def test_old_sentence_is_unchanged(self):
        self.assertEqual(gs.block_sentence(self.B), "no rule gave Ask me first for action type tool_edit")

    def test_agent_and_platform_are_named(self):
        self.assertEqual(gs.block_sentence(self.B, "u-droid", "droid"),
                         "no rule gave Ask me first for action type tool_edit, builder u-droid on droid")

    def test_odd_names_are_dropped(self):
        self.assertEqual(gs.block_sentence(self.B, "bad name\n", "x"), gs.block_sentence(self.B))


if __name__ == "__main__":
    unittest.main()
