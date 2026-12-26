"""G-0707a (E37-13, L1; auditor cycle 3): ONE function (`roleseats.draw_gone`) decides who is left out of a draw. A platform at its usage limit is
never drawn as judge, guide, builder or tester by any path (eligible, pool, pool_counts, the first judge seating, the fallback, the reseat), and a
Bedrock route pause leaves Bedrock agents out of the draw only: it is no usage limit and never defers a vote as `judge_at_limit`. In shadow mode a
queue row whose vote cannot be written to the logbook is kept (deferred), not handed to the owner. Fakes only."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import judgelimit, panelstep, shadow
from umwayi import agents, clienable, panel, queuedecide, roleseats, taskqueue

ROWS = [SimpleNamespace(name=n, platform=p, provider=None, model=m, models=(), aliases=(), kinds=None)
        for n, p, m in (("u-vibe", "vibe", "devstral"), ("u-vibe-build", "vibe", "small"), ("u-codex", "codex", "gpt"),
                        ("u-claude", "claude-code", "sonnet"), ("u-claude-b", "claude-code", "opus"), ("u-droid", "droid", "d"))]
NAMES = [r.name for r in ROWS]
PLAT = {r.name: r.platform for r in ROWS}
SHADOW_GOAL = "# Main goal\n\n## Current module\n\nShadow mode\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        Path(self.root, "main-goal.md").write_text(SHADOW_GOAL, encoding="utf-8")
        for p in (mock.patch.object(agents, "load", return_value=ROWS), mock.patch.object(roleseats, "fits", lambda a, kind: True),
                  mock.patch.object(clienable, "agent_is_on", lambda *a, **k: True),
                  mock.patch.object(shadow, "platforms_of", lambda root, names: [PLAT.get(n) for n in names]),
                  mock.patch.object(shadow, "writers_of", lambda root, names: set()),
                  mock.patch.object(shadow, "switched_off", lambda root, names: set()),
                  mock.patch.object(shadow, "judge_pool", lambda environ=None: tuple(set(PLAT.values())))):
            p.start()
            self.addCleanup(p.stop)

    def limit_vibe(self):
        t = time.time()
        judgelimit.mark(self.root, "u-vibe", until=int(t) + 3600, now=t, share=True)
        return t


class OneBenchTests(Base):
    def test_every_draw_path_leaves_the_limited_platform_out(self):
        t = self.limit_vibe()
        gone = {"u-vibe", "u-vibe-build"}
        for kind in ("builder", "tester", "guide", "judge"):
            self.assertTrue(gone <= roleseats.draw_gone(self.root, kind, t + 1), kind)
            self.assertFalse(gone & set(roleseats.eligible(self.root, kind)), kind)
            owner_list = ["u-vibe-build", "u-codex", "u-claude"]
            self.assertEqual(roleseats.pool(self.root, kind, owner_list), ("u-codex", "u-claude"), kind)  # old code: u-vibe-build stayed
            drawn, total, why = roleseats.pool_counts(self.root, kind)
            self.assertEqual(why.get("out_today"), 2, kind)

    def test_the_first_judge_seating_never_draws_the_limited_platform(self):
        self.limit_vibe()
        for seed in ("a" * 16, "b" * 16, "c" * 16, "d" * 16, "e" * 16, "f" * 16):
            roles = shadow.judges_for("u-codex", NAMES, seed, "k", root=self.root)
            self.assertFalse({"u-vibe", "u-vibe-build"} & set(roles.judges), seed)  # old code: the sibling model of the limited platform could sit in

    def test_the_fallback_and_the_reseat_leave_the_limited_platform_out(self):
        self.limit_vibe()
        got = shadow.judges_fallback(self.root, "u-codex", NAMES, "k")
        self.assertFalse({"u-vibe", "u-vibe-build"} & set(got.judges))

    def test_the_bench_ends_with_the_limit(self):
        t = self.limit_vibe()
        self.assertEqual(roleseats.draw_gone(self.root, "judge", t + 7200), set())


class RoutePauseTests(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(roleseats, "bedrock_names", return_value=frozenset({"u-droid"}))
        p.start()
        self.addCleanup(p.stop)
        roleseats.route_pause_write(self.root, int(time.time()) + 600, 1)

    def test_a_route_pause_is_no_usage_limit(self):
        self.assertNotIn("u-droid", roleseats.out_today(self.root))
        self.assertNotIn("u-droid", judgelimit.out_today(self.root))
        self.assertNotIn("u-droid", shadow._limit_names(self.root, NAMES) - roleseats.draw_gone(self.root, "judge"))

    def test_a_route_pause_still_leaves_the_agent_out_of_every_draw(self):
        for kind in ("builder", "tester", "guide", "judge"):
            self.assertIn("u-droid", roleseats.draw_gone(self.root, kind))
            self.assertNotIn("u-droid", roleseats.eligible(self.root, kind))
        self.assertNotIn("u-droid", roleseats.pool(self.root, "builder", ["u-droid", "u-codex"]))
        roles = shadow.judges_for("u-codex", NAMES, "a" * 16, "k", root=self.root)
        self.assertNotIn("u-droid", roles.judges)

    def test_a_vote_with_a_paused_judge_is_not_deferred_as_judge_at_limit(self):
        roles = panel.Roles("u-codex", ("u-droid", "u-claude"))
        self.assertEqual(panelstep._defer_cause(self.root, roles), "no_seat")  # old code: judge_at_limit
        self.limit_vibe()
        self.assertEqual(panelstep._defer_cause(self.root, panel.Roles("u-codex", ("u-vibe", "u-claude"))), "judge_at_limit")


class LogbookFailureTests(Base):
    WHEN = "2026-12-26"

    def test_in_shadow_mode_a_failed_logbook_write_defers_the_row_and_does_not_hand_it_to_the_owner(self):
        roles = panel.Roles("u-codex", ("u-claude", "u-droid"))
        row = taskqueue.add(self.root, "decision", "Rename the helper file", "Do it.", self.WHEN)

        def judge(root, agent, prompt):
            nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
            return f"{panel.TAG} {nonce} " + json.dumps({"verdict": "accept", "codes": ["ok"], "line": "fine"})
        out = []
        from umwayi import logbook
        with mock.patch.object(shadow, "judges_for", lambda b, names, seed, key, root=None: roles), \
                mock.patch.object(shadow, "log_today", lambda root, when=None: self.WHEN), \
                mock.patch.object(logbook, "append", side_effect=OSError("disk full")):
            got = panelstep.queue_decisions(self.root, "u-codex", NAMES, run=judge, when=self.WHEN, out=out.append, seed="ab" * 8,
                                            auto=True, allowed=lambda rid: True)
        self.assertEqual(got, ["waits"], out)  # old code: ["owner"]
        self.assertEqual(shadow.deferred(self.root), {row.id: "logbook_failed"})
        self.assertIn(panelstep.LINE_DEFERRED % (row.id, panelstep._CAUSE_TEXT["logbook_failed"]), out)
        self.assertNotIn(queuedecide.LINE_OWNER % (row.id, "the vote could not be written to the logbook"), out)


if __name__ == "__main__":
    unittest.main()
