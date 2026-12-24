"""G-0437 (owner, 2026-12-22): "no single helper is used in the same role consecutively". The constant Claude Code seat is gone; every
seat shuffles. The project here is a planted root with made up agent names; nothing of umwayi's own agents.yaml is read."""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import panelstep, shadow
from umwayi import needsyou, panel, rolerotation

SEED = "cd" * 16
PANEL = [("p-muse", "muse"), ("p-opencode", "opencode"), ("p-copilot", "copilot"), ("p-codex", "codex"), ("p-droid", "droid"), ("p-vibe", "vibe")]
PLAT = dict(PANEL + [("author-claude", "claude-code")])
NAMES = [n for n, _ in PANEL]


class Planted(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        for target, value in (("platforms_of", lambda root, names: [PLAT.get(n) for n in names]),
                              ("writers_of", lambda root, names: set())):
            p = mock.patch.object(shadow, target, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch("umwayi.datarule.reads_user_text", lambda root, name, today=None: True)  # G-0536: next_builder reads the data rule
        p.start()
        self.addCleanup(p.stop)

    def vote(self, builder="author-claude", names=NAMES, key="k"):
        return shadow.judges_for(builder, names, SEED, key, root=self.root)


class SeatTests(Planted):
    def test_over_twelve_votes_no_seat_repeats_its_last_holder(self):
        last = {}
        for i in range(12):
            r = self.vote(key=f"G-1/{i}")
            seats = {"judge1": r.judges[0], "judge2": r.judges[1], "reserve": r.reserve}
            for seat, name in seats.items():
                self.assertNotEqual(PLAT[name], last.get(seat), (i, seat, name))
                self.assertIsNone(r.constant)
            self.assertEqual(len({*r.judges, r.reserve}), 3)
            self.assertEqual(r.repeats, ())
            last = {seat: PLAT[name] for seat, name in seats.items()}
        self.assertEqual(rolerotation.last_helpers(self.root), last)

    def test_the_record_is_private_and_holds_names_and_helpers_only(self):
        self.vote()
        path = Path(self.root) / rolerotation.FILE
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        data = json.loads(path.read_text())
        self.assertLessEqual(set(data), {"roles", "used"})  # G-0446: `used` holds helper words and ticks only
        for rec in data["roles"].values():
            self.assertEqual(set(rec), {"agent", "helper"})

    def test_a_seat_with_one_candidate_left_repeats_and_says_so(self):
        names = ["p-muse", "p-opencode"]  # the author is claude: exactly two helpers for two seats
        rolerotation.save(self.root, "judge1", "p-muse", "muse")  # an earlier state in which muse held both seats
        rolerotation.save(self.root, "judge2", "p-muse", "muse")
        r = self.vote(names=names)
        self.assertEqual(r.judges, ("p-opencode", "p-muse"))
        self.assertEqual(r.repeats, ("judge2",), "judge2 had only muse left to take")
        self.assertEqual(shadow.rotation_lines(r), ["Role rotation: p-muse held judge2 last time and is the only candidate left."])
        again = self.vote(names=names, key="k2")
        self.assertEqual(again.judges, ("p-muse", "p-opencode"))
        self.assertEqual(again.repeats, (), "with two helpers the seats swap and nobody sits twice")

    def test_the_author_never_judges_and_the_other_helpers_do(self):
        seen = set()
        for i in range(12):
            r = self.vote(builder="p-muse", key=f"k{i}")
            self.assertNotIn("p-muse", (*r.judges, r.reserve))
            seen |= {*r.judges, r.reserve}
        self.assertEqual(seen, {n for n in NAMES if n != "p-muse"})

    def test_a_switched_off_or_unprobed_helper_is_not_a_panel_name_and_is_never_drawn(self):
        names = [n for n in NAMES if n not in ("p-vibe", "p-codex")]  # the names the project passes are the working ones
        for i in range(12):
            r = self.vote(names=names, key=f"k{i}")
            self.assertFalse({"p-vibe", "p-codex"} & {*r.judges, r.reserve})

    def test_a_reader_only_panel_never_seats_a_writer(self):
        with mock.patch.object(shadow, "writers_of", lambda root, names: {"p-droid"}):
            for i in range(12):
                r = self.vote(key=f"k{i}")
                self.assertNotIn("p-droid", (*r.judges, r.reserve))


class RoleTests(unittest.TestCase):
    def test_take_and_order_move_only_the_last_holders_helper(self):
        helper = {"a": "h1", "b": "h2", "c": "h1"}.get
        self.assertEqual(rolerotation.take(["a", "b", "c"], "h1", helper), ("b", False))
        self.assertEqual(rolerotation.take(["a", "c"], "h1", helper), ("a", True))
        self.assertEqual(rolerotation.take([], "h1", helper), (None, False))
        self.assertEqual(rolerotation.order(["a", "b", "c"], "h1", helper), (["b", "a", "c"], False))
        self.assertEqual(rolerotation.order(["a", "c"], "h1", helper), (["a", "c"], True))
        self.assertEqual(rolerotation.order(["a", "b"], None, helper), (["a", "b"], False))

    def test_a_bad_record_is_empty_and_a_bad_role_is_not_written(self):
        root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        self.assertEqual(rolerotation.load(root), {})
        self.assertFalse(rolerotation.save(root, "king", "x", "y"))
        (Path(root) / ".umwayi").mkdir()
        (Path(root) / rolerotation.FILE).write_text("{not json")
        self.assertEqual(rolerotation.load(root), {})
        self.assertTrue(rolerotation.save(root, "builder", "b1", "h1"))
        self.assertEqual(rolerotation.last_helpers(root), {"builder": "h1"})

    def test_the_seats_line_has_no_constant_words(self):
        r = panel.Roles("a", ("j1", "j2"), False, "r1", 4)
        self.assertEqual(shadow.seats_line(r), "Panel seats: judges j1 and j2, reserve r1 (vote 4 of the rotation).")
        self.assertIsNone(shadow.seats_line(panel.Roles("a", ("j1", "j2"))))


class FixTryTests(Planted):
    def test_the_next_builder_skips_the_helper_that_held_the_seat_last(self):
        plats = {"b-old": "opencode", "b-one": "codex", "b-two": "droid"}
        rolerotation.save(self.root, "builder", "b-one-earlier", "codex")
        with mock.patch.object(needsyou, "_platforms", lambda root: plats), \
                mock.patch.object(needsyou.clienable, "agent_is_on", lambda platform, environ=None, provider=None: True), \
                mock.patch.object(needsyou.gs, "read_goal", lambda root, goal: {"guide": "g"}), \
                mock.patch.object(needsyou.gs, "read_task", lambda root, goal, task: {}), \
                mock.patch.object(needsyou.gs, "task_roles", lambda g, t: {"builder": "b-old", "tester": "t"}):
            self.assertEqual(needsyou.next_builder(self.root, "G-1", "T-01", ["b-old", "b-one", "b-two"]), "b-two")
            rolerotation.save(self.root, "builder", "b-two", "droid")
            self.assertEqual(needsyou.next_builder(self.root, "G-1", "T-01", ["b-old", "b-one", "b-two"]), "b-one")
            rolerotation.save(self.root, "builder", "b-one", "codex")
            self.assertEqual(needsyou.next_builder(self.root, "G-1", "T-01", ["b-old", "b-one"]), "b-one", "the only candidate left")


from tests.test_panel_approves import BuilderTurnTests as _Turns
from umwayi import goalstate as gs


class ApprovalRotationTests(_Turns):
    # the inherited tests of the base class run again here with the rotation record; they must pass the same way
    def test_over_goals_no_builder_or_tester_helper_repeats_and_the_three_roles_differ(self):
        self.g_approved()
        helper = needsyou._platforms(self.root).get
        builders, testers = ("claude-build", "oc-build", "claude-build2"), ("kiro-test", "oc-build", "claude-build2")
        last_b = last_t = None
        for n in range(6):
            ok, builder, tester = self.approve_with(builders, testers)
            self.assertTrue(ok, (n, self.said))
            guide = gs.read_goal(self.root, gs.list_goals(self.root)[-1])["guide"]
            self.assertEqual(len({builder, tester, guide}), 3, (n, builder, tester, guide))
            if last_b is not None:
                self.assertNotEqual(helper(builder), last_b, (n, "builder", builder))
            if last_t is not None:
                self.assertNotEqual(helper(tester), last_t, (n, "tester", tester))
            last_b, last_t = helper(builder), helper(tester)
        self.assertEqual(rolerotation.last_helpers(self.root)["builder"], last_b)
        self.assertFalse(any(line.startswith("Role rotation:") for line in self.said if "only candidate" not in line))
