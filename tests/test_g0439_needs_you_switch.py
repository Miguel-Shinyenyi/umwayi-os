"""G-0439 (the gaps the G-0437 builder reported): the needs_you_panel switch, the limits pause for replans and automatic answers,
the fix try builder that skips a helper that does not work, the guide drawn through the role record, and the repeat line that is
true. A planted project (a temporary root) and fakes for the judges; no Modal run, no network."""
import datetime
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import boot, container, panelstep, snapshot
from tests import test_g0437_panel_answers_needs_you as t37, test_g0437b_role_rotation as t37b, test_loop_guide_turn as tg, test_panel_approves as tpa
from umwayi import goalloop, goalstate as gs, needsyou, rolerotation, sessionprobe, switches

TODAY = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
PAUSED = {"UMWAYI_LIMITS_PAUSED": "1"}
SAID_ON = ("Switch: needs_you_panel on (the panel answers the needs you list before the owner; "
           "turn off with: python3 -m deploy.container switch self needs_you_panel off)")


def fill_day(root, n=None):
    """Make the Boot start counter of today hold the ceiling (or n)."""
    folder = Path(root) / boot.MARKER_DIR
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{boot.COUNT_PREFIX}{TODAY}").write_text(f"{boot.ceiling() if n is None else n}\n", encoding="ascii")


class SwitchTests(unittest.TestCase):
    def setUp(self):
        self.store = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.store, ignore_errors=True))
        self.project = types.SimpleNamespace(id="self")

    def test_the_line_is_the_one_the_owner_gave(self):
        self.assertEqual(switches.LINE_NEEDS_YOU_ON % "self", SAID_ON)
        self.assertIn("needs_you_panel", switches.ALL_NAMES)

    def test_default_on_then_the_owner_turns_it_off_and_on_with_the_switch_command(self):
        self.assertTrue(container.switch_states(self.project, self.store, {})[switches.NEEDS_YOU_NAME])
        out = []
        self.assertEqual(container.switch_set(self.project, self.store, "needs_you_panel", False, out=out.append)["exit"], 0)
        self.assertEqual(snapshot.needs_you_word(self.store), "off")
        self.assertFalse(container.switch_states(self.project, self.store, {})[switches.NEEDS_YOU_NAME])
        container.switch_set(self.project, self.store, "needs_you_panel", True, out=out.append)
        self.assertEqual(snapshot.needs_you_word(self.store), "on")
        self.assertTrue(container.switch_states(self.project, self.store, {})[switches.NEEDS_YOU_NAME])
        self.assertNotIn("needs_you_panel", switches.NAMES, "not a spend switch: the first line of a slice is as before")

    def test_the_environment_word_beats_the_flag(self):
        snapshot.set_switch(self.store, "needs_you_panel", False)
        self.assertTrue(switches.needs_you_is_on({"UMWAYI_NEEDS_YOU_PANEL": "1"}, snapshot.needs_you_word(self.store)))
        snapshot.set_switch(self.store, "needs_you_panel", True)
        self.assertFalse(switches.needs_you_is_on({"UMWAYI_NEEDS_YOU_PANEL": "0"}, snapshot.needs_you_word(self.store)))
        self.assertTrue(switches.needs_you_is_on({}, ""))

    def test_the_word_the_driver_reads_is_the_one_the_mechanism_reads(self):
        self.assertEqual(switches.NEEDS_YOU_ENV, needsyou.ENV)
        self.assertTrue(needsyou.enabled({"UMWAYI_NEEDS_YOU_PANEL": "1"}))
        self.assertFalse(needsyou.enabled({"UMWAYI_NEEDS_YOU_PANEL": "0"}))
        import inspect
        src = inspect.getsource(container)
        self.assertIn("env[switches.NEEDS_YOU_ENV]", src)
        self.assertIn("switches.LINE_NEEDS_YOU_ON", src)


class DayCeilingTests(t37.Base):
    def test_the_gate_enforces_the_ceiling_and_the_pause_only_counts_it(self):
        out = []
        self.assertTrue(panelstep._day_gate(self.root, {}, out.append))
        fill_day(self.root)
        self.assertFalse(panelstep._day_gate(self.root, {}, out.append))
        self.assertIn(panelstep.LINE_DAY_HELD.format(n=boot.ceiling(), t=boot.ceiling()), out)
        out.clear()
        self.assertTrue(panelstep._day_gate(self.root, PAUSED, out.append))
        self.assertIn(panelstep.LINE_DAY_PAUSED.format(n=boot.ceiling(), t=boot.ceiling()), out)

    def test_the_hard_stop_and_an_unreadable_counter_hold_even_while_paused(self):
        fill_day(self.root, boot.BOOT_HARD_STOP_PER_DAY)
        self.assertFalse(panelstep._day_gate(self.root, PAUSED, lambda t: None))
        fill_day(self.root, 0)
        (Path(self.root) / boot.MARKER_DIR / f"{boot.COUNT_PREFIX}{TODAY}").write_text("not a number\n")
        self.assertFalse(panelstep._day_gate(self.root, PAUSED, lambda t: None))

    def test_an_automatic_answer_waits_for_the_owner_at_the_ceiling(self):
        goal = self.cap_goal("no_model", "no_model")
        fill_day(self.root)
        got, given = self.run_vote(goal)
        self.assertEqual((got.startswith("answered"), given), (False, []), self.out)
        self.assertTrue(any("day ceiling" in line for line in self.out), self.out)

    def test_while_paused_the_answer_goes_on_over_the_ceiling_and_the_count_is_printed(self):
        goal = self.cap_goal("no_model", "no_model")
        fill_day(self.root)
        got, given = self.run_vote(goal, environ=PAUSED)
        self.assertEqual((got, given), ("answered_yes", ["yes"]), self.out)
        self.assertTrue(any("counted, not enforced" in line for line in self.out), self.out)

    def test_below_the_ceiling_the_answer_goes_through_as_before(self):
        goal = self.cap_goal("no_model", "no_model")
        fill_day(self.root, boot.ceiling() - 1)
        self.assertEqual(self.run_vote(goal)[0], "answered_yes", self.out)


class ReplanCeilingTests(t37.RoundCase):
    def refused(self):
        from umwayi import panel
        self.verdicts = {"muse-code": "reject", "opencode": "reject"}
        return self.row_goal()

    def test_a_replan_counts_one_start_and_the_ceiling_sends_the_next_to_the_owner(self):
        goal = self.refused()
        fill_day(self.root, 0)
        self.assertEqual(self.vote(goal), "replan", self.out)
        self.assertEqual(boot.read_count(self.root, TODAY), 1)
        fill_day(self.root)
        got = self.vote(self.refused_again())
        self.assertNotEqual(got, "replan", self.out)

    def refused_again(self):
        return self.row_goal()

    def test_while_paused_the_replan_goes_on_over_the_ceiling(self):
        goal = self.refused()
        fill_day(self.root)
        self.assertEqual(self.vote(goal, environ=PAUSED), "replan", self.out)
        self.assertTrue(self.said("counted, not enforced"), self.out)
        self.assertEqual(boot.read_count(self.root, TODAY), boot.ceiling() + 1)


class WorkingBuilderTests(t37b.Planted):
    PLATS = {"b-old": "opencode", "b-one": "codex", "b-two": "droid"}

    def pick(self, builders=("b-old", "b-one", "b-two")):
        with mock.patch.object(needsyou, "_platforms", lambda root: self.PLATS), \
                mock.patch.object(needsyou.clienable, "agent_is_on", lambda platform, environ=None, provider=None: True), \
                mock.patch.object(needsyou.gs, "read_goal", lambda root, goal: {"guide": "g"}), \
                mock.patch.object(needsyou.gs, "read_task", lambda root, goal, task: {}), \
                mock.patch.object(needsyou.gs, "task_roles", lambda g, t: {"builder": "b-old", "tester": "t"}):
            return needsyou.next_builder(self.root, "G-1", "T-01", list(builders))

    def record(self, cli, ok):
        path = Path(self.root) / sessionprobe.FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        data = sessionprobe.load(self.root)
        data[cli] = {"day": TODAY, "ok": ok}
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_no_record_at_all_skips_nobody(self):
        self.assertEqual(self.pick(), "b-one")

    def test_a_helper_whose_recorded_probe_did_not_work_is_skipped(self):
        self.record("codex", False)
        self.assertEqual(self.pick(), "b-two")

    def test_a_helper_whose_probe_worked_is_kept(self):
        self.record("codex", True)
        self.assertEqual(self.pick(), "b-one")

    def test_every_helper_failing_leaves_none(self):
        self.record("codex", False)
        self.record("droid", False)
        self.assertIsNone(self.pick())

    def test_a_record_of_another_helper_does_not_skip_this_one(self):
        self.record("claude", False)
        self.assertEqual(self.pick(), "b-one")


class GuideRoleRecordTests(tg.GuideTurnTests):
    def test_with_no_record_the_turn_is_the_old_turn(self):
        last = self.g["guide"]
        self.assertEqual(self.turn(f"{last},oc-guide,claude-guide2")[0], "oc-guide")

    def test_the_helper_that_held_the_guide_seat_last_time_sits_out(self):
        last = self.g["guide"]
        rolerotation.save(self.root, "guide", "oc-guide", "opencode")
        self.assertEqual(self.turn(f"{last},oc-guide,claude-guide2")[0], "claude-guide2")
        rolerotation.save(self.root, "guide", "claude-guide2", "claude-code")
        self.assertEqual(self.turn(f"{last},oc-guide,claude-guide2")[0], "oc-guide")

    def test_with_one_candidate_left_it_repeats(self):
        last = self.g["guide"]
        rolerotation.save(self.root, "guide", last, "claude-code")
        self.assertEqual(self.turn(last)[0], last)

    def test_the_loop_writes_the_guide_into_the_record_and_says_a_true_repeat_once(self):
        said = []
        ctx = types.SimpleNamespace(root=self.ctx.root, say=said.append)
        goalloop._note_guide(ctx, "oc-guide")
        self.assertEqual(rolerotation.last_helpers(self.root)["guide"], "opencode")
        self.assertEqual(said, [])
        goalloop._note_guide(ctx, "oc-guide")
        # G-0686d: the same moment adds the one fixed `Draw:` line that counts why the pool is small
        self.assertEqual(said[0], rolerotation.repeat_line("oc-guide", "guide"))
        self.assertEqual(len(said), 2)
        self.assertTrue(said[1].startswith("Draw: guide seat: "), said[1])
        goalloop._note_guide(ctx, "not-listed")
        self.assertEqual(rolerotation.last_helpers(self.root)["guide"], "opencode")


class RepeatLineTests(tpa.BuilderTurnTests):
    def repeat_lines(self):
        return [line for line in self.said if line.startswith("Role rotation:")]

    def test_a_refused_first_choice_that_forces_a_fall_back_prints_no_repeat_line(self):
        self.g_approved()
        rolerotation.save(self.root, "builder", "claude-build", "claude-code")
        ok, builder, *_ = self.approve(("oc-short", "claude-build2"))  # oc-short is refused, claude-build2 is of the helper of last time
        self.assertEqual((ok, builder), (True, "claude-build2"))
        self.assertEqual(self.repeat_lines(), [], self.said)

    def test_the_only_candidate_left_prints_the_repeat_line(self):
        self.g_approved()
        rolerotation.save(self.root, "builder", "claude-build", "claude-code")
        ok, builder, *_ = self.approve(("claude-build2",))
        self.assertEqual((ok, builder), (True, "claude-build2"))
        self.assertEqual(self.repeat_lines(), ["Role rotation: one candidate for builder: claude-build2."])  # G-0614: a pool of one


if __name__ == "__main__":
    unittest.main()
