"""G-0619 items A, B, E: the owner list reads one state and does not flap, a plan is the panel's only while the panel can still
decide it, and a plan that goes to the owner is told once. Planted root, fakes only."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import notify, panelstep
from tests.test_g0612_owner_list_quiet import Quiet
from umwayi import goalloop, kill, logbook, needsyou, panel
from umwayi import goalstate as gs


def sent_entry(case, goal, result="owner (gate_asks)"):
    logbook.append(case.root, panel.vote_entry(case.when, f"the plan of goal {goal}", panel.Roles("g", ("j1", "j2")),
                                               None, None, 1, result))


def lines_for(case, goal):
    return [l for l in goalloop.waiting_for_owner(case.qctx()) if f"plan of goal {goal}" in l]


class PanelDecides(Quiet):
    def setUp(self):
        super().setUp()
        goalloop._OWNER_LAST.clear()
        self.addCleanup(goalloop._OWNER_LAST.clear)

    def on(self, value=True):
        p = mock.patch.object(needsyou, "enabled", lambda environ=None: value)
        p.start()
        self.addCleanup(p.stop)

    def test_panel_on_and_no_vote_the_panel_decides_and_no_command_is_shown(self):
        self.on()
        goal = self.g_start()
        self.assertEqual(lines_for(self, goal), [])
        self.assertTrue(goalloop._panel_decides(self.qctx(), goal))

    def test_panel_off_the_manual_command_is_shown(self):
        self.on(False)
        goal = self.g_start()
        self.assertIn("umwayi goal approve", lines_for(self, goal)[0])
        self.assertFalse(goalloop._panel_decides(self.qctx(), goal))

    def test_a_plan_sent_to_the_owner_shows_the_command(self):
        self.on()
        goal = self.g_start()
        sent_entry(self, goal)
        self.assertIn("umwayi goal approve", lines_for(self, goal)[0])

    def test_the_kill_switch_means_the_panel_does_not_decide(self):
        self.on()
        goal = self.g_start()
        with mock.patch.object(kill, "stopped", lambda state: True):
            self.assertFalse(goalloop._panel_decides(self.qctx(), goal))
            self.assertEqual(len(lines_for(self, goal)), 1)

    def test_a_plan_approved_by_the_panel_is_never_listed(self):
        self.on()
        goal = self.g_approved()
        self.assertEqual(lines_for(self, goal), [])


class TwoViews(PanelDecides):
    """Two processes with different views: the loop read the plan as waiting, the panel then approved it."""

    def test_a_goal_approved_after_the_first_read_is_not_listed(self):
        self.on(False)
        goal = self.g_start()
        real = gs.read_goal
        calls = {"n": 0}

        def view(root, name):
            g = dict(real(root, name))
            calls["n"] += 1
            if name == goal and calls["n"] > 1:  # the second read of the record sees the approval of the other process
                g["approved"] = True
            return g
        with mock.patch.object(gs, "read_goal", view):
            self.assertEqual(lines_for(self, goal), [])

    def test_an_unreadable_logbook_does_not_make_an_owner_plan_vanish(self):
        self.on()
        goal = self.g_start()
        sent_entry(self, goal)
        self.assertEqual(len(lines_for(self, goal)), 1)
        with mock.patch.object(logbook, "read_checked", side_effect=OSError("busy")):
            self.assertEqual(len(lines_for(self, goal)), 1)  # the last good read stands

    def test_one_failed_read_is_read_again(self):
        self.on()
        goal = self.g_start()
        sent_entry(self, goal)
        real, n = logbook.read_checked, {"n": 0}

        def flaky(root):
            n["n"] += 1
            if n["n"] == 1:
                raise OSError("busy")
            return real(root)
        with mock.patch.object(logbook, "read_checked", flaky):
            self.assertEqual(len(lines_for(self, goal)), 1)


class OneMessage(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.path = str(Path(d) / "state.json")
        self.env = {notify.STATE_ENV: self.path, notify.TOPIC_ENV: "umwayi-test-topic-0123456789"}
        self.posts = []
        self.post = lambda url, data, headers: (self.posts.append(data), 200)[1]

    def test_the_panel_message_is_sent_once_per_goal(self):
        for _ in range(3):
            panelstep._tell("plan:G-M0111", "Panel: the plan of goal G-M0111 goes to you (gate_asks). x.", self.env, self.post)
        self.assertEqual(len(self.posts), 1)
        self.assertIn("plan:G-M0111", json.load(open(self.path))["sent"])

    def test_tell_does_not_repeat_what_the_panel_told(self):
        panelstep._tell("plan:G-M0111", "Panel: the plan of goal G-M0111 goes to you (gate_asks). x.", self.env, self.post)
        msg = notify.Message("plans:G-M0111", "owner", "p: 1 plan(s) wait for your approval (G-M0111).")
        self.assertEqual(notify.plans_once([msg], json.load(open(self.path))["sent"]), [])

    def test_the_panel_does_not_repeat_what_tell_told(self):
        self.assertEqual(notify.plans_once([notify.Message("plans:G-A1", "owner", "t")], []).__len__(), 1)
        notify.save_sent(self.path, {"sent": ["plan:G-M0111"], "digest": "", "records": []})
        panelstep._tell("plan:G-M0111", "Panel: the plan of goal G-M0111 waits for you (x). y.", self.env, self.post)
        self.assertEqual(self.posts, [])

    def test_a_plans_message_with_a_new_goal_is_kept(self):
        msg = notify.Message("plans:G-1,G-2", "owner", "t")
        self.assertEqual(len(notify.plans_once([msg], ["plan:G-1"])), 1)
        self.assertEqual(notify._row_keys(msg), ["plan:G-1", "plan:G-2"])

    def test_with_no_store_the_message_goes_as_before(self):
        env = {notify.TOPIC_ENV: "umwayi-test-topic-0123456789"}
        panelstep._tell("plan:G-1", "Panel: the plan of goal G-1 goes to you (x). y.", env, self.post)
        panelstep._tell("plan:G-1", "Panel: the plan of goal G-1 goes to you (x). y.", env, self.post)
        self.assertEqual(len(self.posts), 2)


if __name__ == "__main__":
    unittest.main()
