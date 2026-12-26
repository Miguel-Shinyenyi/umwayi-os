"""G-0705k (E37-10, E37-08; e2e37 10:44 to 10:46): six queue votes ended with no verdict, "no judge of another platform can sit in", because
vibe was at its usage limit and only the guide answered. In shadow mode the revote now takes another model of a platform already drawn
(same roster, no new seat), and a vote no seat can finish is kept and asked first in the next slice. Two accepts still come from two
platforms when two platforms are free. Fakes only: a planted root, no network, no subprocess."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import judgelimit, judgeslice, panelstep, shadow
from umwayi import panel, queuedecide, taskqueue

SHADOW_GOAL = "# Main goal\n\n## Current module\n\nShadow mode\n"
TABLE = (("claude", "claude-code"), ("vibe", "vibe"), ("codex", "codex"), ("droid", "droid"))
BUILDER = "u-builder-claude"
GUIDE, SPARE, VIBE, CODEX = "u-guide-claude", "u-spare-claude", "u-vibe", "u-codex"
POOL = ("claude-code", "vibe", "codex", "droid")


def plats(root, names):
    return [next((p for start, p in TABLE if str(n).split("-", 1)[-1].startswith(start) or str(n).endswith(start)), None) for n in names]


def line(nonce, word="accept"):
    return f"{panel.TAG} {nonce} " + json.dumps({"verdict": word, "codes": ["ok"], "line": "fine"})


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        Path(self.root, "main-goal.md").write_text(SHADOW_GOAL, encoding="utf-8")
        self.limit = {VIBE}
        for p in (mock.patch.object(shadow, "platforms_of", lambda root, names: [self.plat(n) for n in names]),
                  mock.patch.object(shadow, "writers_of", lambda root, names: set()),
                  mock.patch.object(shadow, "switched_off", lambda root, names: set()),
                  mock.patch.object(shadow, "judge_pool", lambda environ=None: POOL),
                  mock.patch.object(shadow, "_limit_names", lambda root, names=(): set(self.limit)),
                  mock.patch.object(judgelimit, "out_today", lambda root, day=None, now=None: set(self.limit))):
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def plat(name):
        for key, plat in (("claude", "claude-code"), ("vibe", "vibe"), ("codex", "codex")):
            if key in name:
                return plat
        return None


class SeatTests(Base):
    NAMES = [BUILDER, GUIDE, SPARE, VIBE]

    def roles(self):
        return panel.Roles(BUILDER, (GUIDE, VIBE))

    def test_old_rule_finds_no_judge_of_another_platform(self):
        self.assertIsNone(shadow.reseat_next(self.root, BUILDER, self.NAMES, self.roles(), VIBE))

    def test_fallback_gives_another_model_of_a_drawn_platform(self):
        self.assertEqual(shadow.reseat_fallback(self.root, BUILDER, self.NAMES, self.roles(), VIBE), SPARE)

    def test_fallback_never_seats_a_judge_at_its_usage_limit_or_the_builder_or_a_seated_judge(self):
        self.limit = {VIBE, SPARE}
        self.assertIsNone(shadow.reseat_fallback(self.root, BUILDER, self.NAMES, self.roles(), VIBE))

    def test_another_platform_wins_when_one_is_free(self):
        names = self.NAMES + [CODEX]
        self.assertEqual(shadow._reseated(self.root, BUILDER, names, self.roles(), [VIBE]).judges, (GUIDE, CODEX))

    def test_two_silent_seats_do_not_get_the_same_agent(self):
        names = [BUILDER, GUIDE, SPARE, VIBE, "u-spare2-claude"]
        got = shadow.reseated_fallback(self.root, BUILDER, names, panel.Roles(BUILDER, (GUIDE, VIBE)), [GUIDE, VIBE])
        self.assertEqual(len(set(got.judges)), 2)
        self.assertNotIn(VIBE, got.judges)


class RevoteTests(Base):
    NAMES = [BUILDER, GUIDE, SPARE, VIBE]

    def test_a_split_vote_gets_a_fallback_judge_and_a_verdict(self):
        roles = panel.Roles(BUILDER, (GUIDE, VIBE))
        first = panel.Verdict("accept", ("ok",), "fine")
        asked, said = [], []

        def ask(r):
            asked.append(r.judges)
            return first, panel.Verdict("accept", ("ok",), "fine"), 2
        new, a, b, rnd = panelstep._revote(self.root, BUILDER, self.NAMES, roles, first, None, 1, "queue", said.append, ask)
        self.assertEqual(asked, [(GUIDE, SPARE)])
        self.assertEqual(new.judges, (GUIDE, SPARE))
        self.assertEqual((a.verdict, b.verdict, rnd), ("accept", "accept", 2))
        self.assertEqual(len(said), 1)
        self.assertIn(f"judge {VIBE} is at its usage limit", said[0])
        self.assertIn(f"rotation seats {SPARE} and the vote is asked again", said[0])

    def test_the_no_seat_line_is_said_once_per_slice(self):
        roles = panel.Roles(BUILDER, (GUIDE, VIBE))
        first = panel.Verdict("accept", ("ok",), "fine")
        judgeslice.begin(self.root, "s1")
        said = []
        for _ in range(3):
            panelstep._revote(self.root, BUILDER, [BUILDER, GUIDE, VIBE], roles, first, None, 1, "queue", said.append, lambda r: (None, None, 1))
        self.assertEqual(said, [panelstep.REVOTE_NONE_SHADOW])
        judgeslice.begin(self.root, "s2")
        panelstep._revote(self.root, BUILDER, [BUILDER, GUIDE, VIBE], roles, first, None, 1, "queue", said.append, lambda r: (None, None, 1))
        self.assertEqual(said, [panelstep.REVOTE_NONE_SHADOW] * 2)

    def test_outside_shadow_mode_too_a_free_agent_of_the_roster_takes_the_seat(self):  # G-0710c: the work goes on in or out of shadow mode
        Path(self.root, "main-goal.md").write_text("# Main goal\n\n## Current module\n\nOther\n", encoding="utf-8")
        roles = panel.Roles(BUILDER, (GUIDE, VIBE))
        said, asked = [], []
        panelstep._revote(self.root, BUILDER, self.NAMES, roles, panel.Verdict("accept", ("ok",), "f"), None, 1, "queue", said.append,
                          lambda r: asked.append(r) or (None, None, 1))
        self.assertEqual(len(asked), 1)
        self.assertIn(SPARE, asked[0].judges)
        self.assertNotIn(panelstep.REVOTE_NONE, said)


class QueueDeferTests(Base):
    WHEN = "2026-12-26"

    def setUp(self):
        super().setUp()
        self.out, self.silent = [], {VIBE}
        roles = panel.Roles(BUILDER, (GUIDE, VIBE))
        for p in (mock.patch.object(shadow, "judges_for", lambda b, names, seed, key, root=None: roles),
                  mock.patch.object(shadow, "log_vote", lambda *a, **k: True),
                  mock.patch.object(shadow, "log_today", lambda root, when=None: self.WHEN)):
            p.start()
            self.addCleanup(p.stop)

    def judge(self, root, agent, prompt):
        if agent in self.silent:
            return ""
        return line(prompt.rsplit("Nonce: ", 1)[1].strip())

    def run_rows(self, names, **kw):
        return panelstep.queue_decisions(self.root, BUILDER, names, run=self.judge, when=self.WHEN, out=self.out.append, seed="ab" * 8,
                                         auto=True, allowed=lambda rid: True, **kw)

    def test_a_seat_that_is_free_ends_the_vote_with_a_verdict_not_no_verdict(self):
        taskqueue.add(self.root, "decision", "Rename the helper file", "Do it.", self.WHEN)
        got = self.run_rows([BUILDER, GUIDE, SPARE, VIBE])
        self.assertEqual(got, ["answered"], self.out)
        self.assertFalse(any("gave no verdict" in l for l in self.out), self.out)

    def test_with_no_seat_the_vote_is_deferred_and_asked_first_next_slice(self):
        names = [BUILDER, GUIDE, VIBE]
        old = taskqueue.add(self.root, "decision", "Rename the helper file", "Do it.", self.WHEN)
        judgeslice.begin(self.root, "s1")
        self.assertEqual(self.run_rows(names), ["waits"], self.out)
        self.assertEqual(shadow.deferred(self.root), {old.id: "judge_at_limit"})
        self.assertIn(panelstep.LINE_DEFERRED % (old.id, panelstep._CAUSE_TEXT["judge_at_limit"]), self.out)
        self.assertFalse(any("gave no verdict" in l for l in self.out), self.out)
        # the next slice: a newer row exists, the deferred one is asked first (limit 1 shows the order), and a seat has returned
        newer = taskqueue.add(self.root, "decision", "Another plain row", "Do it.", self.WHEN)
        judgeslice.begin(self.root, "s2")
        self.limit, self.silent = set(), set()
        asked = []
        orig = self.judge
        self.judge = lambda root, agent, prompt: (asked.append(prompt), orig(root, agent, prompt))[1]
        self.assertEqual(self.run_rows(names, limit=1), ["answered"], self.out)
        self.assertIn(old.id, asked[0])
        self.assertEqual(shadow.deferred(self.root), {})
        self.assertEqual([r.status for r in taskqueue.list_rows(self.root) if r.id == newer.id], ["open"])

    def test_the_no_seat_line_is_one_per_slice_for_many_rows(self):
        names = [BUILDER, GUIDE, VIBE]
        for n in range(4):
            taskqueue.add(self.root, "decision", f"Plain row {n}", "Do it.", self.WHEN)
        judgeslice.begin(self.root, "s1")
        self.run_rows(names)
        self.assertEqual(sum(1 for l in self.out if l == panelstep.REVOTE_NONE_SHADOW), 1, self.out)

    def test_deferral_store_rejects_bad_input(self):
        self.assertFalse(shadow.defer_vote(self.root, "../x", "no_seat"))
        self.assertFalse(shadow.defer_vote(self.root, "Q-1", "other"))
        self.assertEqual(shadow.deferred(self.root), {})
        self.assertTrue(shadow.defer_vote(self.root, "Q-1", "no_seat"))
        self.assertEqual(shadow.deferred(self.root), {"Q-1": "no_seat"})
        self.assertTrue(shadow.undefer_vote(self.root, "Q-1"))
        self.assertEqual(shadow.deferred(self.root), {})


if __name__ == "__main__":
    unittest.main()
