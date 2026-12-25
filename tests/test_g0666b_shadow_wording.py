"""G-0666b (e2e 31, owner 2026-12-25: in shadow mode there is no user): no line tells the owner to act when automation can solve it.
Fakes only: a planted root, no network, no subprocess."""
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import boot, driver, judgelog, judgeslice, notify, panelstep, rootstate, shadow
from umwayi import goal as gl, needsyou, panel

SHADOW_GOAL = "# Main goal\n\n## Current module\n\nShadow mode\n"


def planted(shadow_on):
    root = tempfile.mkdtemp()
    if shadow_on:
        Path(root, "main-goal.md").write_text(SHADOW_GOAL, encoding="utf-8")
    return root


class RevoteTests(unittest.TestCase):
    def say(self, root):
        said = []
        roles = panel.Roles("b", ("j1", "j2"))
        with mock.patch.object(shadow, "_reseated", lambda *a, **k: roles):
            panelstep._revote(root, "b", [], roles, None, None, 1, "plan", said.append, lambda r: (None, None))
        return said

    def test_shadow_mode_does_not_blame_the_owner(self):
        said = self.say(planted(True))
        self.assertEqual(said, [panelstep.REVOTE_NONE_SHADOW])
        self.assertNotIn("owner decides", said[0])
        self.assertIn("next slice", said[0])

    def test_other_modes_keep_the_old_text(self):
        self.assertEqual(self.say(planted(False)), [panelstep.REVOTE_NONE])


class NotifyTests(unittest.TestCase):
    def texts(self, shadow_on):
        new = rootstate.RootState(False, 0, ("Q-M0219",), {}, ("G-M0124",), {}, shadow=shadow_on)
        return [m.text for m in notify.events("self", "2026-12-25", None, new, 300)]

    def test_no_plan_or_queue_notice_in_shadow_mode(self):
        self.assertEqual(self.texts(True), [])

    def test_the_notices_stay_outside_shadow_mode(self):
        got = " ".join(self.texts(False))
        self.assertIn("queue decision(s) wait for you", got)
        self.assertIn("plan(s) wait for your approval", got)

    def test_state_reads_the_mode_from_the_main_goal(self):
        self.assertTrue(rootstate._shadow(planted(True)))
        self.assertFalse(rootstate._shadow(planted(False)))


class BootLineTests(unittest.TestCase):
    def test_no_approve_command_in_shadow_mode(self):
        line = boot.waiting_line("G-M0117", True, 3, shadow=True)
        self.assertNotIn("goal approve", line)
        self.assertIn("panel vote", line)

    def test_the_command_stays_outside_shadow_mode(self):
        self.assertIn("goal approve", boot.waiting_line("G-M0117", True, 3))


class FaultWordTests(unittest.TestCase):
    def test_a_panel_error_says_its_text_cut_to_80(self):
        got = driver._fault_words(panel.PanelError("x" * 200))
        self.assertEqual(got, "fault PanelError: " + "x" * 80)

    def test_another_class_says_its_name_only(self):
        self.assertEqual(driver._fault_words(ValueError("/secret/path")), "fault ValueError")


class SaidOnceTests(unittest.TestCase):
    def test_a_key_is_said_once_per_slice(self):
        root = tempfile.mkdtemp()
        judgeslice.begin(root, "s1")
        self.assertTrue(judgeslice.said_once(root, "stays:G-1:T-01"))
        self.assertFalse(judgeslice.said_once(root, "stays:G-1:T-01"))
        judgeslice.begin(root, "s2")
        self.assertTrue(judgeslice.said_once(root, "stays:G-1:T-01"))


class SkipLabelTests(unittest.TestCase):
    def label(self, word):
        return driver.Driver.fix_label(types.SimpleNamespace(_fix_word=word))

    def test_the_label_is_true(self):
        self.assertEqual(self.label("handed"), "handed_to_goal_creation")
        self.assertEqual(self.label("waits"), "gap_slots_full")

    def test_with_goal_creation_follows_the_gap_row(self):
        rec = {"reason": "fix_cap"}
        with mock.patch("umwayi.goalstate.read_task", lambda *a, **k: rec), mock.patch.object(gl, "handled_gap", lambda *a, **k: ("Q-1", 1, 6)):
            self.assertTrue(panelstep.with_goal_creation("/x", "G-1", "T-01"))
        with mock.patch("umwayi.goalstate.read_task", lambda *a, **k: rec), mock.patch.object(gl, "handled_gap", lambda *a, **k: None), \
                mock.patch.object(gl, "waiting_gap", lambda *a, **k: None):
            self.assertFalse(panelstep.with_goal_creation("/x", "G-1", "T-01"))

    def test_recheck_line_is_not_a_needs_you_line(self):
        self.assertFalse(needsyou.LINE_RECHECK.startswith("Needs you"))


class JudgeWordTests(unittest.TestCase):
    def word(self, timed):
        j = judgelog.JudgeLog(lambda line: None)
        j.per["a"], j.bad["a"] = 1, True
        j.unavailable.add("a")  # an empty reply with exit 3 is out for the vote too
        if timed:
            j.timed.add("a")
        got = []
        root = tempfile.mkdtemp()
        with mock.patch("umwayi.agentresults.record", lambda r, agent, role, word, secs, **k: got.append(word)):
            j._record_result(root, "a", 0, 0.0)
        return got

    def test_an_empty_reply_is_not_a_timeout(self):
        self.assertEqual(self.word(False), ["exit_nonzero"])

    def test_a_real_timeout_is_one(self):
        self.assertEqual(self.word(True), ["timeout"])


if __name__ == "__main__":
    unittest.main()
