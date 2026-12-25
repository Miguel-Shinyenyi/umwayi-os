"""G-0458 (guide point 2): the rule that no panel judge is the builder holds now that every judge rotates over all helpers and the
constant Claude Code seat is gone. The rule as written (docs/panel.md, `panel.pick`): the builder is never a judge or the reserve, and
the helper (platform) of the builder gives no judge, whoever of that helper builds. It is by helper. The one stated exception is a
panel of only two helpers (`Roles.same_helper`): then the second judge is another agent of the builder's helper, never the builder.
The draw runs through the real `shadow.judges_for` (real vote counter, real role record) for the plan, answer, queue and pull request
keys. Only the agents file reads are faked."""
import tempfile
import unittest
from unittest import mock

from deploy import judgelimit, judgeslice, shadow
from umwayi import rolerotation

SEED = "ef" * 16
PANEL = [("g-claude", "claude-code"), ("g-muse", "muse"), ("g-opencode", "opencode"), ("g-copilot", "copilot"),
         ("g-codex", "codex"), ("g-droid", "droid")]  # six: the panel holds two to ten agents
BUILDERS = [(f"{n}-builder", p) for n, p in PANEL] + PANEL  # a builder outside the panel list, and each member as builder
PLAT = dict(PANEL + [(f"{n}-builder", p) for n, p in PANEL])
KEYS = ("plan G-0001", "answer G-0001 T-01", "queue Q-0001", "pr 7")


class Planted(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        for obj, target, value in ((shadow, "platforms_of", lambda root, names: [PLAT.get(n) for n in names]),
                                   (shadow, "writers_of", lambda root, names: set()),
                                   (shadow, "judge_pool", lambda environ=None: tuple(p for _, p in PANEL)),
                                   (judgelimit, "out_today", lambda root, *a, **k: set()),
                                   (judgeslice, "out_slice", lambda root, *a, **k: set())):
            p = mock.patch.object(obj, target, value)
            p.start()
            self.addCleanup(p.stop)

    def check(self, builder, plat, names, state):
        r = shadow.judges_for(builder, names, SEED, state, root=self.root)
        seated = [*r.judges] + ([r.reserve] if r.reserve else [])
        self.assertNotIn(builder, seated, (builder, state))
        self.assertEqual(len(set(r.judges)), 2, (builder, state))
        if not r.same_helper:  # the rule: by agent name AND by helper
            for n in seated:
                self.assertNotEqual(PLAT[n], plat, (builder, state, n))
        return r


class JudgeNotBuilderTests(Planted):
    def test_over_many_rotation_states_for_all_four_votes_no_judge_is_the_builder_or_of_its_helper(self):
        names = [n for n, _ in PANEL]
        for builder, plat in BUILDERS:
            for i in range(14):  # the counter and the record move on with each draw: 14 states per builder
                for key in KEYS:
                    self.check(builder, plat, names, f"{key}/{i}")

    def test_with_the_record_of_used_seats_preset_to_every_order(self):
        names = [n for n, _ in PANEL]
        helpers = [p for _, p in PANEL]
        for shift in range(len(helpers)):
            rolerotation.mark_used(self.root, "judge", helpers[shift:] + helpers[:shift])
            for builder, plat in BUILDERS:
                for key in KEYS:
                    self.check(builder, plat, names, f"{key}/s{shift}")

    def test_a_panel_with_the_builder_in_it_never_seats_it(self):
        names = [n for n, _ in PANEL]
        for builder, plat in PANEL:
            for i in range(10):
                r = self.check(builder, plat, names, f"pr {i}")
                self.assertEqual(r.builder, builder)

    def test_the_two_helper_exception_still_never_seats_the_builder_itself(self):
        names = ["g-claude", "g-claude-builder", "g-muse"]
        r = shadow.judges_for("g-claude-builder", names, SEED, "pr 9", root=self.root)
        self.assertNotIn("g-claude-builder", r.judges)
        self.assertTrue(r.same_helper)


if __name__ == "__main__":
    unittest.main()
