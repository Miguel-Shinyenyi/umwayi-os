"""G-0399 (Q-1150, guide G-0356 point 3): no judge of a vote is the builder of the change, or an agent of the builder's helper, on any
platform, including droid and copilot running as the builder. Covers the draw (panel.pick), the stand in of a silent judge
(shadow.reseat_next) and the revote of the plan and answer votes. Fakes only."""
import unittest
from unittest import mock

from deploy import shadow
from umwayi import panel

SEED = "ab" * 16
MEMBERS = [("u-guide", "claude-code"), ("u-muse", "muse"), ("u-opencode", "opencode"), ("u-copilot", "copilot"), ("u-droid", "droid")]
PLATFORM_OF = dict(MEMBERS)
NAMES = [n for n, _ in MEMBERS]
# a builder agent of each helper that has a seat on the panel: its own name, never the panel member's name
BUILDERS = [(f"{n}-build", p) for n, p in MEMBERS] + [(n, p) for n, p in MEMBERS]


class PickTests(unittest.TestCase):
    def test_no_judge_is_the_builder_or_of_its_helper_for_every_builder_and_vote(self):
        for builder, plat in BUILDERS:
            for vote in [None] + list(range(10)):
                r = panel.pick(SEED, f"G-0001/T-{vote}", builder, plat, MEMBERS, constant="claude-code",
                               pool=shadow.JUDGE_RESUME_PLATFORMS, vote=vote)
                self.assertNotIn(builder, r.judges, (builder, vote))
                self.assertEqual(len(set(r.judges)), 2, (builder, vote))
                for j in r.judges:
                    self.assertNotEqual(PLATFORM_OF[j], plat, (builder, vote, j))
                if r.reserve is not None:
                    self.assertNotEqual(r.reserve, builder)
                    self.assertNotEqual(PLATFORM_OF[r.reserve], plat)

    def test_every_platform_of_the_helpers_is_covered_as_a_builder(self):
        covered = {p for _, p in BUILDERS}
        self.assertEqual(covered, {"claude-code", "muse", "opencode", "copilot", "droid"})
        self.assertTrue(covered <= set(panel.PANEL_PLATFORMS))
        self.assertTrue({"droid", "copilot"} <= covered)

    def test_a_platform_with_no_seat_on_the_panel_cannot_be_the_builder(self):
        with self.assertRaises(panel.PanelError):
            panel.pick(SEED, "k", "u-kiro", "kiro", MEMBERS, constant="claude-code", pool=shadow.JUDGE_RESUME_PLATFORMS, vote=1)


class ReseatTests(unittest.TestCase):
    def patched(self):
        plats = lambda root, names: [PLATFORM_OF.get(n, PLATFORM_OF.get(n.replace("-build", ""))) for n in names]  # noqa: E731
        for target, value in (("platforms_of", plats), ("writers_of", lambda root, names: set())):
            p = mock.patch.object(shadow, target, value)
            p.start()
            self.addCleanup(p.stop)

    def test_a_stand_in_is_never_the_builder_or_of_the_builders_helper(self):
        self.patched()
        order = NAMES + [b for b, _ in BUILDERS if b.endswith("-build")]
        for builder, plat in BUILDERS:
            for vote in range(8):
                roles = panel.pick(SEED, f"G-0002/{vote}", builder, plat, MEMBERS, constant="claude-code",
                                   pool=shadow.JUDGE_RESUME_PLATFORMS, vote=vote)
                for silent in roles.judges:
                    seat = shadow.reseat_next("root", builder, order, roles, silent)
                    if seat is None:
                        continue
                    self.assertNotEqual(seat, builder, (builder, vote, silent))
                    self.assertNotIn(seat, roles.judges, (builder, vote, silent))
                    self.assertNotEqual(shadow.platforms_of("root", [seat])[0], plat, (builder, vote, silent, seat))

    def test_reseated_roles_keep_the_builder_out_of_the_judges(self):
        self.patched()
        order = NAMES + ["u-droid-build"]
        roles = panel.pick(SEED, "G-0003/1", "u-droid-build", "droid", MEMBERS, constant="claude-code",
                           pool=shadow.JUDGE_RESUME_PLATFORMS, vote=1)
        new = shadow._reseated("root", "u-droid-build", order, roles, [roles.judges[1]])
        self.assertNotIn("u-droid-build", new.judges)
        self.assertEqual(new.builder, "u-droid-build")


if __name__ == "__main__":
    unittest.main()
