"""G-0669 (the owner, 2026-12-25): u-codex and u-vibe sit on the self panel as read only stand-ins, so two verdicts exist when Copilot fails and
Droid is out of usage. Real code in temp roots (the 49 name roster of test_g0650); no network, no subprocess."""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import shadow
from tests.test_g0650_roster_judges import PANEL, agents_yaml
from umwayi import roleseats, routeplatform

REPO = Path(__file__).resolve().parent.parent
POOL = ("claude-code", "opencode", "copilot", "droid", "codex", "vibe")
SEEDS = [("%02x" % i) * 16 for i in range(24)]


class StandInTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)
        (self.root / "agents.yaml").write_text(agents_yaml(str(self.work)))
        p = mock.patch.object(shadow, "judge_pool", lambda environ=None: POOL)  # the switches of the machine do not matter here
        p.start()
        self.addCleanup(p.stop)

    def draw(self, seed, key="pr 1", builder="u-builder"):
        return shadow.judges_for(builder, PANEL, seed, key, root=str(self.root))

    def platform(self, name):
        return dict(zip(PANEL, shadow.platforms_of(self.root, PANEL)))[name]

    def test_the_shipped_panel_names_codex_and_vibe_and_is_a_real_panel(self):
        raw = json.loads((REPO / "deploy" / "projects.json").read_text(encoding="utf-8"))
        project = [p for p in raw["projects"] if p["id"] == "self"][0]
        self.assertEqual(project["panel"][:len(PANEL)], PANEL)  # G-0672n: the shipped panel grew (agy, cursor, grok); the fixture keeps the six names this test draws from
        self.assertTrue({"u-codex", "u-vibe"} <= set(project["panel"]))
        self.assertIsNone(shadow.panel_problem(self.root, PANEL))
        for name in ("u-codex", "u-vibe"):  # the stand-ins are readers, never writers
            self.assertNotIn(name, shadow.writers_of(self.root, PANEL))

    def test_with_copilot_failing_and_droid_unready_a_codex_stand_in_gives_the_second_verdict(self):
        roleseats.mark_not_ready(self.root, "u-copilot", "exit_2")
        roleseats.mark_not_ready(self.root, "u-droid", "usage_limit")
        roleseats.mark_not_ready(self.root, "u-vibe", "sign_in")  # only OpenCode and Codex are left besides the author's helper
        for i, seed in enumerate(SEEDS):
            roles = self.draw(seed, f"pr {i}")
            self.assertEqual({self.platform(j) for j in roles.judges}, {"opencode", "codex"}, seed)  # two judges of two helpers: two verdicts
            self.assertNotIn("u-copilot", (*roles.judges, roles.reserve))
            self.assertNotIn("u-droid", (*roles.judges, roles.reserve))

    def test_codex_is_drawn_among_the_judges_when_only_copilot_and_droid_are_out(self):
        roleseats.mark_not_ready(self.root, "u-copilot", "exit_2")
        roleseats.mark_not_ready(self.root, "u-droid", "usage_limit")
        seen = set()
        for i, seed in enumerate(SEEDS):
            roles = self.draw(seed, f"pr {i}")
            self.assertEqual(len(set(roles.judges)), 2)
            self.assertEqual(len({self.platform(j) for j in roles.judges}), 2)
            seen |= {self.platform(j) for j in (*roles.judges, roles.reserve) if j}
        self.assertTrue({"codex", "vibe"} <= seen, seen)  # both stand-ins sit in a seat or in reserve

    def test_a_candidate_with_a_not_ready_mark_is_never_drawn(self):
        for why in ("usage_limit", "sign_in", "payment_required", "exit_2"):
            roleseats.mark_not_ready(self.root, "u-codex", why)
            for i, seed in enumerate(SEEDS):
                roles = self.draw(seed, f"{why} {i}")
                self.assertNotIn("u-codex", (*roles.judges, roles.reserve), (why, seed))

    def test_a_codex_author_never_judges_and_no_codex_agent_sits_beside_it(self):
        for i, seed in enumerate(SEEDS):
            roles = self.draw(seed, f"pr {i}", builder="u-codex-build")
            self.assertNotIn("u-codex", (*roles.judges, roles.reserve))  # the author's helper gives no judge
            self.assertEqual(len(set(roles.judges)), 2)

    def test_the_codex_read_route_is_read_only_and_the_write_route_is_not_used_for_a_judge(self):
        argv = routeplatform.exec_argv("codex", "/bin/codex", "PROMPT", write=False)
        self.assertEqual(argv[argv.index("-s") + 1], "read-only")
        self.assertNotIn("workspace-write", argv)
        self.assertNotIn("danger-full-access", argv)
        resume = routeplatform.exec_argv("codex", "/bin/codex", "PROMPT", session_id="0199a213-81c0-7800-8aa1-bbab2a035a53", resume=True, write=False)
        self.assertNotIn("workspace-write", resume)  # `exec resume` has no sandbox word: the thread of a reader was made read only (G-0398)
        self.assertNotIn("codex", routeplatform.NO_READ_ONLY)
        self.assertIn("workspace-write", routeplatform.exec_argv("codex", "/bin/codex", "PROMPT", write=True))  # only the build row writes


if __name__ == "__main__":
    unittest.main()
