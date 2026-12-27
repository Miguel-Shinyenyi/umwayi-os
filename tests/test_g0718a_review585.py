"""G-0718a (guide review G-0412 of pull request 585). Fakes only: no network, no helper.

1. The accept binds to the head that merges; merge_green_first, the watcher and the merge step all go through the same gates.
2. The body line `Owner stop: yes` is not read by the watcher, merge_green_first or the merge step (owner order 2026-12-27: no owner stop
   pull requests in shadow mode); the panel verdict, the Yes rule, panel_merges, the veto window, the kill switch and the never list decide.
5. repair_corrupt renames one folder inside the named platform's session directory and nowhere else.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, panelstep, shadow
from tests import test_g0717x_merge_path as base
from tests.test_panelstep import Case as StepCase
from umwayi import helpersession, kill, mergewatch, panel

HEAD, OTHER = base.HEAD, base.OTHER


class HeadBinding(StepCase):
    def test_the_merge_command_names_the_judged_head(self):
        with mock.patch.object(panelstep.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0)
            self.assertTrue(panelstep._gh_merge("/r", 7, HEAD))
        argv = run.call_args[0][0]
        self.assertEqual(argv[argv.index("--match-head-commit") + 1], HEAD)

    def test_a_merge_goes_to_the_head_that_was_judged(self):
        self.ready()
        self.assertEqual(self.merge(), ("merged", "agree"))
        self.assertEqual(self.merges, [(7, HEAD)])

    def test_a_push_between_the_facts_and_the_head_read_is_not_judged_or_merged(self):  # old code: the new head was merged unjudged after the window
        self.ready()
        self.facts["head"] = HEAD
        self.heads = [OTHER, OTHER]
        self.assertEqual(self.merge(defer=True), ("not_merged", "head_moved"))
        self.assertEqual((self.asked, self.merges), ([], []))

    def test_a_push_after_the_accept_voids_it_at_the_end_of_the_window(self):
        self.ready()
        self.assertEqual(self.merge(defer=True), (panelstep.WAITING, HEAD))
        out = panelstep.finish(self.root, 7, HEAD, gh=lambda r, n: self.facts, head_of=lambda r, n: OTHER,
                               do_merge=lambda r, n, h: self.merges.append((n, h)) or True, out=self.said.append,
                               environ={"NTFY_TOPIC": "t" * 20}, post=lambda u, d, h: 200)
        self.assertEqual(out, ("not_merged", "head_moved"))
        self.assertEqual(self.merges, [])


class Gates(StepCase):
    """The one merge step and the one finish are what merge_green_first, the watcher and the loop all call; each gate holds in both."""

    def finish(self, **kw):
        args = dict(gh=lambda r, n: self.facts, head_of=lambda r, n: HEAD, do_merge=lambda r, n, h: self.merges.append((n, h)) or True,
                    out=self.said.append, environ={"NTFY_TOPIC": "t" * 20}, post=lambda u, d, h: 200)
        args.update(kw)
        return panelstep.finish(self.root, 7, HEAD, **args)

    def test_the_kill_switch_stops_the_merge_step_and_the_finish(self):
        self.ready()
        kill.turn_on(self.root, self.when)
        self.assertEqual(self.merge(), ("not_merged", "kill_switch"))
        self.assertEqual(self.finish(), ("not_merged", "owner_said_stop"))
        self.assertEqual(self.merges, [])

    def test_the_never_list_stops_the_merge_step_and_the_finish(self):
        self.ready()
        self.facts["paths"] = ["rules.yaml"]
        self.assertEqual(self.merge(), ("not_merged", panel.never_delegated(["rules.yaml"])))
        self.assertEqual(self.finish(), ("not_merged", "never_list"))
        self.assertEqual(self.merges, [])

    def test_the_veto_file_stops_the_finish_and_the_owner_yes_rule_stops_the_merge_step(self):
        self.assertEqual(self.merge(), ("not_merged", "gate_asks"))  # no Yes rule for goal_merge
        (self.root / panelstep.VETO_FILE).write_text("", encoding="utf-8")
        self.assertEqual(self.finish(), ("not_merged", "owner_said_stop"))
        self.assertEqual(self.merges, [])

    def test_the_body_line_owner_stop_is_not_read_by_the_merge_step_or_the_finish(self):
        self.ready()
        self.facts["owner_stop"] = True  # not a key this step reads
        self.facts["body"] = "Owner stop: yes\n"
        self.assertEqual(self.merge(), ("merged", "agree"), self.said)
        self.assertEqual(self.finish(), ("merged", "agree"))
        self.assertFalse(any("Owner stop" in line for line in self.said))


class DriverGates(unittest.TestCase):
    setUp = base.Watcher.setUp
    plant_vote = base.Watcher.plant_vote
    make = base.Watcher.make

    def test_with_panel_merges_off_green_first_asks_nothing(self):
        d = self.make(merges=False)
        with mock.patch.object(panelstep, "merge", side_effect=AssertionError("asked")):
            self.assertEqual(d.merge_green_first(), 0)
        self.assertEqual(mergewatch.read(self.home), [])

    def test_the_stop_file_of_the_driver_stops_the_watcher_and_green_first(self):
        d = self.make()
        (self.home / driver.STOP_FLAG).write_text("", encoding="utf-8")
        self.assertEqual(d.merge_watch(), [])
        self.assertEqual(d.merge_green_first(), 0)

    def test_the_watcher_and_green_first_do_not_read_the_owner_stop_line(self):  # old code: the watcher skipped it, green first never asked
        d = self.make()
        self.facts = dict(base.READY, owner_stop=True)
        self.assertEqual(d.merge_watch(), [{"pr": 7, "head": HEAD}])
        self.assertFalse(any("Owner stop" in line for line in self.said))
        asked = []
        self.assertEqual(d.merge_judged(merge=lambda root, n, *a, **kw: asked.append(n) or ("not_merged", "x")), 1)
        self.assertEqual(asked, [7])

    def test_green_first_calls_the_merge_step_and_a_push_after_the_window_opened_is_judged_again(self):
        d = self.make()
        (self.home / driver.SHADOW_FILE).write_text(json.dumps(panel.shadow_row(7, "docs", "merge", True)) + "\n", encoding="utf-8")
        calls = []

        def merge(root, n, *a, **kw):
            calls.append(("merge", n))
            return panelstep.WAITING, HEAD

        def finish(root, n, head, **kw):
            calls.append(("finish", n, head))
            return panelstep.MERGED, "agree"

        d.merge_watch()
        self.assertEqual(d.merge_judged(merge=merge, finish=finish), 1)
        self.assertEqual(calls, [("merge", 7)])
        wait = json.loads((self.home / driver.MERGE_WAITS).read_text(encoding="utf-8"))["7"]
        self.assertEqual(wait["head"], HEAD)
        self.clock = wait["at"] + 1  # the window is over, the head is the same: the finish merges the judged head
        d.now = lambda: self.clock
        self.assertEqual(d.merge_judged(merge=merge, finish=finish), 1)
        self.assertEqual(calls[-1], ("finish", 7, HEAD))
        (self.home / driver.MERGE_WAITS).write_text(json.dumps({"7": {"head": HEAD, "at": self.clock - 5}}), encoding="utf-8")
        self.head = OTHER  # a push after the accept: the window is dropped and the new head is judged again
        self.plant_vote(7, OTHER)
        self.assertEqual(d.merge_judged(merge=merge, finish=finish), 1)
        self.assertEqual(calls[-1], ("merge", 7))


class RepairCorruptStaysInside(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root, self.home, self.outside = self.tmp / "root", self.tmp / "home", self.tmp / "outside"
        for p in (self.root, self.home, self.outside):
            p.mkdir()
        self.sid = helpersession.helper_session_id("proj", "u-copilot", 2)
        helpersession._write_record(self.root, "u-copilot", {"agent": "u-copilot", "platform": "copilot", "project": "proj", "generation": 2,
                                                            "started": "2026-12-20", "count": 5})

    def repair(self):
        return helpersession.repair_corrupt(self.root, "u-copilot", "copilot", self.home, today="2026-12-27")

    def test_the_line_names_the_old_and_the_new_folder(self):
        (self.home / ".copilot/session-state" / self.sid).mkdir(parents=True)
        said = self.repair()
        self.assertIn(self.sid + ".aside-2026-12-27", said)
        self.assertIn(f"the old name was {self.sid}", said)

    def test_a_linked_session_directory_is_not_renamed_through(self):
        (self.outside / self.sid).mkdir()
        (self.home / ".copilot").mkdir()
        os.symlink(self.outside, self.home / ".copilot/session-state")
        self.assertIn("the record only", self.repair())
        self.assertTrue((self.outside / self.sid).is_dir())

    def test_a_linked_parent_of_the_session_directory_is_not_renamed_through(self):
        (self.outside / "session-state" / self.sid).mkdir(parents=True)
        os.symlink(self.outside, self.home / ".copilot")
        self.assertIn("the record only", self.repair())
        self.assertTrue((self.outside / "session-state" / self.sid).is_dir())

    def test_a_name_that_could_leave_the_directory_is_refused(self):
        for name in ("..", ".", "a/b", "../x", ".hidden", "", "a\\b"):
            self.assertFalse(helpersession._inside_session_folder(self.home, ".copilot/session-state", name), name)
        (self.home / ".copilot/session-state/ok").mkdir(parents=True)
        self.assertTrue(helpersession._inside_session_folder(self.home, ".copilot/session-state", "ok"))

    def test_a_record_with_a_path_as_its_id_renames_nothing_but_the_derived_id(self):
        (self.home / ".copilot").mkdir()
        (self.home / ".copilot/x").mkdir()
        rec = helpersession.read_record(self.root, "u-copilot")
        rec["cli_id"] = "../x"
        helpersession._write_record(self.root, "u-copilot", rec)
        self.repair()
        self.assertTrue((self.home / ".copilot/x").is_dir())

    def test_a_platform_with_no_listed_folder_moves_nothing(self):
        (self.home / ".copilot/session-state" / self.sid).mkdir(parents=True)
        helpersession._write_record(self.root, "u-other", {"agent": "u-other", "platform": "aider", "project": "proj", "generation": 0,
                                                          "started": "2026-12-20", "count": 1})
        helpersession.repair_corrupt(self.root, "u-other", "aider", self.home, today="2026-12-27")
        self.assertTrue((self.home / ".copilot/session-state" / self.sid).is_dir())


if __name__ == "__main__":
    unittest.main()
