"""G-0394 (Q-1132; owner, 2026-12-21): the Claude Code seat is constant, two seats shuffle on every vote, and a silent row
is never an agreeing row. Names and platforms here are made up."""
import unittest

from deploy import shadow
from deploy.driver import rows_still_needed
from umwayi import panel

SEED = "ab" * 16
MEMBERS = [("claude-g", "claude-code"), ("muse-a", "muse"), ("opencode-a", "opencode"), ("copilot-a", "copilot"),
           ("droid-a", "droid")]
POOL = shadow.JUDGE_RESUME_PLATFORMS


def pick(author, plat, members=MEMBERS, key="k", seed=SEED):
    return panel.pick(seed, key, author, plat, members, constant="claude-code", pool=POOL)


class SeatTests(unittest.TestCase):
    def test_claude_is_always_the_first_judge(self):
        for i in range(30):
            r = pick("muse-a", "muse", key=f"k{i}")
            self.assertEqual(r.judges[0], "claude-g")
            self.assertNotIn("muse-a", (*r.judges, r.reserve))
            self.assertEqual(len({*r.judges, r.reserve}), 3)

    def test_the_other_seats_shuffle(self):
        seen = {pick("muse-a", "muse", key=f"k{i}").judges[1] for i in range(60)}
        self.assertGreater(len(seen), 1)

    def test_author_claude_draws_two(self):
        r = pick("claude-g", "claude-code")
        self.assertNotIn("claude-g", (*r.judges, r.reserve))
        self.assertEqual(len(set(r.judges)), 2)

    def test_non_resume_platform_is_never_drawn(self):
        members = MEMBERS + [("kiro-a", "kiro")]
        for i in range(40):
            r = pick("muse-a", "muse", members, key=f"k{i}")
            self.assertNotIn("kiro-a", (*r.judges, r.reserve))

    def test_panel_without_claude_is_as_before(self):
        members = [m for m in MEMBERS if m[1] != "claude-code"]
        a = pick("muse-a", "muse", members)
        b = panel.pick(SEED, "k", "muse-a", "muse", members)
        self.assertEqual(a.judges, b.judges)

    def test_the_reserve_sits_in_first(self):
        r = pick("muse-a", "muse")
        self.assertIsNotNone(r.reserve)
        self.assertEqual(r.judges[0], "claude-g")


class RotationTests(unittest.TestCase):
    def votes(self, author, plat, n=8, start=5):
        return [panel.pick(SEED, f"k{i}", author, plat, MEMBERS, constant="claude-code", pool=POOL, vote=start + i)
                for i in range(n)]

    def test_every_pool_member_sits_and_none_twice_in_a_row(self):
        rs = self.votes("claude-g", "claude-code")  # four others are available
        sat = [set(r.judges) for r in rs]
        self.assertEqual(set().union(*sat), {"muse-a", "opencode-a", "copilot-a", "droid-a"})
        for a, b in zip(sat, sat[1:]):
            self.assertFalse(a & b)
        for i in range(0, 8, 2):  # every member before one repeats
            self.assertEqual(len(sat[i] | sat[i + 1]), 4)

    def test_constant_seat_rotation_with_a_non_claude_author_skips_it(self):
        rs = self.votes("muse-a", "muse")
        seated = set()
        for r in rs:
            self.assertEqual(r.judges[0], "claude-g")
            self.assertNotIn("muse-a", (*r.judges, r.reserve))
            seated |= set(r.judges[1:]) | {r.reserve}
        self.assertEqual(seated, {"opencode-a", "copilot-a", "droid-a"})
        self.assertEqual({r.judges[1] for r in rs}, {"opencode-a", "copilot-a", "droid-a"})

    def test_no_vote_is_the_seed_draw(self):
        a = panel.pick(SEED, "k", "muse-a", "muse", MEMBERS, constant="claude-code", pool=POOL)
        self.assertIsNone(a.vote)

    def test_line(self):
        r = pick("muse-a", "muse")
        r = panel.Roles(r.builder, r.judges, False, r.reserve, 7, r.constant)
        self.assertTrue(shadow.seats_line(r).startswith("Panel seats: constant claude-g, drawn "))
        self.assertTrue(shadow.seats_line(r).endswith("(vote 7 of the rotation)."))
        self.assertIsNone(shadow.seats_line(pick("muse-a", "muse")))


class CounterTests(unittest.TestCase):
    def test_counter_moves_after_each_vote(self):
        import tempfile
        root = tempfile.mkdtemp()
        a, b, c = (shadow.next_vote(root, SEED) for _ in range(3))
        self.assertEqual((b, c), (a + 1, a + 2))
        self.assertTrue((__import__("pathlib").Path(root) / shadow.SEAT_COUNT_FILE).is_file())

    def test_unreadable_counter_fails_closed(self):
        import tempfile, pathlib
        root = pathlib.Path(tempfile.mkdtemp())
        (root / ".umwayi").mkdir()
        (root / shadow.SEAT_COUNT_FILE).write_text("junk")
        self.assertIsNone(shadow.next_vote(str(root), SEED))


def row(match, silent=False, cls="plan", i=0):
    votes = [{"agent": "a", "verdict": "none" if silent else "accept", "codes": [], "line": ""},
             {"agent": "b", "verdict": "accept", "codes": [], "line": ""}]
    return {"id": f"{cls}:{i}", "class": cls, "panel": "owner", "match": match, "votes": votes}


class CountTests(unittest.TestCase):
    def test_silent_row_is_not_counted(self):
        rows = [row(True, i=1), row(True, silent=True, i=2)]
        self.assertTrue(panel.is_silent(rows[1]))
        self.assertFalse(panel.is_silent(rows[0]))
        self.assertEqual(rows_still_needed(rows, "plan", 3), 2)
        self.assertEqual(panel.may_turn_on(rows, "plan", 2), (False, 1))
        self.assertEqual(panel.may_turn_on(rows + [row(True, i=3)], "plan", 2), (True, 2))

    def test_silent_disagreeing_row_does_not_block(self):
        self.assertEqual(rows_still_needed([row(False, silent=True)], "plan", 3), 3)


if __name__ == "__main__":
    unittest.main()
