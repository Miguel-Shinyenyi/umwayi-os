"""G-0448 (owner, 2026-12-22: "for platforms like droid have them do the same rotation as opencode when a free limit hits a model;
when all models are spent then move on to another helper; not just droid, other helpers with multiple free models").

Every route CLI with a model flag takes `models:` and moves to its next model only on a usage limit. When every model of a helper
is used up for the day the helper is at its limit for that day: the role draws skip it, and the next day it is back. Fakes only."""
import contextlib
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from umwayi import agents, helpersession, kill, modelturn, rolerotation, roleseats, routeplatform
from tests.test_g0447_all_role_rotation import Planted

DAY1, DAY2 = "2026-12-22", "2026-12-23"
CLI = {"droid": "droid", "vibe": "vibe", "codex": "codex", "antigravity": "agy", "copilot": "copilot", "cursor": "agent", "grok": "grok", "hermes": "hermes"}


class _FakeRun:
    script, seen = [], []

    def __init__(self, root, agent, prompt, clock, **kw):
        self.agent, self.model_gone_name, self.model_used_up = agent, None, False

    def go(self):
        type(self).seen.append(self.agent.model)
        code, klass = type(self).script.pop(0)
        agents._LAST_ROUTE.clear()
        agents._LAST_ROUTE.update(limit=klass == "usage_limit", klass=klass)
        return agents.Result(code, [f"ran {self.agent.model}"])


class RotationEveryPlatformTests(unittest.TestCase):
    def build(self, platform):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / kill.STATE_DIR).mkdir()
        _FakeRun.seen, _FakeRun.script = [], []
        self.agent = agents.Agent(name="d", platform=platform, command=CLI[platform], transport="cli", workdir="/w", max_turns=7,
                                  models=("m-two", "m-three"))
        for p in (mock.patch.object(agents, "_Run", _FakeRun), mock.patch.object(agents, "load", lambda r, g=None: [self.agent]),
                  mock.patch.object(agents, "with_workdir", lambda r, a, w: a), mock.patch.object(agents, "check_prompt", lambda p, pl: p),
                  mock.patch.object(agents, "check_options", lambda a, c, m, e: agents.RunOptions()),
                  mock.patch.object(helpersession, "use", lambda *a, **k: contextlib.nullcontext(None))):
            p.start()
            self.addCleanup(p.stop)

    def go(self, day, *script):
        _FakeRun.script = list(script)
        return agents.run_agent(self.root, "d", "do it", lambda: day)

    def test_every_platform_has_a_model_flag_and_the_validator_takes_models(self):
        for platform in CLI:
            self.assertEqual(routeplatform.model_words(platform, "m-two")[1], "m-two", platform)
            base = Path(tempfile.mkdtemp())
            self.addCleanup(lambda w=base: __import__("shutil").rmtree(w, ignore_errors=True))
            work, root = base / "w", base / "r"
            work.mkdir()
            root.mkdir()
            text = f"agents:\n  - name: a\n    platform: {platform}\n    command: {CLI[platform]}\n    workdir: {work}\n    models: [m-two]\n"
            self.assertEqual(agents.check_text(text, root)[1], [], platform)

    def test_a_usage_limit_moves_to_model_two_and_another_failure_does_not(self):
        for platform in CLI:
            with self.subTest(platform=platform):
                self.build(platform)
                self.go(DAY1, (1, "network"))
                self.assertEqual(_FakeRun.seen, [None])
                _FakeRun.seen = []
                r = self.go(DAY1, (1, "usage_limit"), (0, "other"))
                self.assertEqual((r.code, _FakeRun.seen), (0, [None, "m-two"]))
                self.assertEqual(roleseats.helpers_out(self.root), set())

    def test_all_models_used_up_marks_the_helper_and_the_next_day_it_is_back(self):
        for platform in CLI:
            with self.subTest(platform=platform):
                self.build(platform)
                r = self.go(DAY1, (1, "usage_limit"), (1, "usage_limit"), (1, "usage_limit"))
                self.assertTrue(any(l.startswith("Helper d: every free model is used up until ") and l.endswith(", the next helper takes the seat.") for l in r.lines), r.lines)
                self.assertEqual(roleseats.helpers_out(self.root), {platform})
                self.assertIn("d", roleseats.out_today_names(self.root))
                later = time.time() + 40 * 86400  # G-0456: a return time, not a day: after the longest window (a month) the helper is back
                self.assertEqual(roleseats.helpers_out(self.root, now=later), set())
                with mock.patch.object(time, "time", return_value=later):
                    again = self.go(DAY2, (0, "other"))  # the next ask is the probe
                self.assertEqual(again.code, 0)
                self.assertEqual(_FakeRun.seen[-1], None)
        self.assertEqual(oct((self.root / roleseats.HELPER_FILE).stat().st_mode & 0o777), "0o600")


class DrawSkipsTheHelperTests(Planted):
    def test_a_helper_with_every_model_used_up_is_skipped_in_every_draw_and_back_the_next_day(self):
        roleseats.mark_helper(self.root, "droid")
        roleseats.mark_out(self.root, "r-droid")
        for kind in ("builder", "tester", "guide"):
            names = roleseats.eligible(self.root, kind)
            self.assertFalse(any(self.plat[n] == "droid" for n in names), kind)
        from deploy import judgelimit
        self.assertTrue({"r-droid", "w-droid"} <= judgelimit.out_today(self.root))
        seen = {self.plat[self.draw("tester", ["r-codex", "r-claude-code"])] for _ in range(9)}
        self.assertEqual(seen, set(__import__("tests.test_g0447_all_role_rotation", fromlist=["TESTERS"]).TESTERS) - {"droid"})
        with mock.patch.object(time, "time", return_value=time.time() + 40 * 86400):  # G-0456: back once the return time has passed
            self.assertTrue(any(self.plat[n] == "droid" for n in roleseats.eligible(self.root, "tester")))

    def test_the_next_builder_after_a_failure_is_not_a_helper_with_every_model_used_up(self):
        from umwayi import needsyou
        roleseats.mark_helper(self.root, "codex")
        with mock.patch.object(needsyou.gs, "read_goal", return_value={"guide": "r-claude-code"}), \
             mock.patch.object(needsyou.gs, "read_task", return_value={}), \
             mock.patch.object(needsyou.gs, "task_roles", return_value={"builder": "w-claude-code", "tester": "r-muse"}):
            got = needsyou.next_builder(self.root, "G-1", "T-01", ["w-codex", "w-copilot"])
        self.assertIsNotNone(got)
        self.assertNotEqual(self.plat[got], "codex")


if __name__ == "__main__":
    unittest.main()
