"""G-0705k (E37-13, e2e37 10:49:40): u-vibe-build was drawn as the swap target while judge u-vibe was at its usage limit until 11:42.
The limit mark held only agents of the same login AND model. A usage limit now also benches every agent of the platform and provider
in every draw (`roleseats.eligible`) and as a judge seat. Fakes only."""
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import judgelimit, shadow
from umwayi import agents, clienable, roleseats


def row(name, platform, model, provider=None):
    return SimpleNamespace(name=name, platform=platform, provider=provider, model=model, models=(), aliases=(), kinds=None)


ROWS = [row("u-vibe", "vibe", "devstral"), row("u-vibe-build", "vibe", "devstral-small"), row("u-codex", "codex", "gpt")]


class PlatformLimitTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        for p in (mock.patch.object(agents, "load", return_value=ROWS), mock.patch.object(roleseats, "fits", lambda a, kind: True),
                  mock.patch.object(clienable, "agent_is_on", lambda *a, **k: True)):
            p.start()
            self.addCleanup(p.stop)

    def mark_judge(self, t):
        judgelimit.mark(self.root, "u-vibe", until=int(t) + 3600, now=t, share=True)

    def test_a_judge_usage_limit_benches_the_other_model_of_the_platform(self):
        t = time.time()
        self.mark_judge(t)
        self.assertEqual(roleseats.platform_limited(self.root, now=t + 1), {"u-vibe", "u-vibe-build"})
        got = roleseats.eligible(self.root, "builder")
        self.assertNotIn("u-vibe-build", got)
        self.assertIn("u-codex", got)

    def test_the_bench_ends_with_the_limit(self):
        t = time.time()
        self.mark_judge(t)
        self.assertEqual(roleseats.platform_limited(self.root, now=t + 7200), set())

    def test_a_slow_start_mark_does_not_bench_the_platform(self):
        t = time.time()
        judgelimit.mark(self.root, "u-vibe", until=int(t) + 3600, now=t)
        self.assertEqual(roleseats.platform_limited(self.root, now=t + 1), set())

    def test_no_judge_of_the_platform_sits_in(self):
        self.mark_judge(time.time())
        self.assertTrue({"u-vibe", "u-vibe-build"} <= shadow._limit_names(self.root, ["u-vibe", "u-vibe-build"]))


if __name__ == "__main__":
    unittest.main()
