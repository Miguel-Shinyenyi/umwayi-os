"""G-0532: a Claude Code run that ends at its usage limit is written into the record that every role draw reads, with the return time its
message named; every role draw (builder, tester, guide) skips it until then. Fakes only."""
import time
import unittest

from tests.test_g0447_all_role_rotation import Planted
from tests.test_g0449_limits_session_muse import Base, DAY1, _Fake
from umwayi import agents, roleseats


class ClaudeLimitTests(Base):
    def run_text(self, text, code=1):
        class Run(_Fake):
            def go(self_):
                agents._LAST_ROUTE.clear()
                self_.model_used_up = False  # Claude Code sets no flag: only its words tell
                return agents.Result(code, [text])
        import unittest.mock as mock
        with mock.patch.object(agents, "_Run", Run):
            return agents.run_agent(self.root, "d", "do it", lambda: DAY1)

    def build_claude(self):
        self.build(agents.Agent(name="d", platform="claude-code", command="claude", transport="cli", workdir="/w", max_turns=7))

    def test_the_hit_your_limit_text_marks_the_agent_and_the_helper_out(self):
        self.build_claude()
        res = self.run_text("You've hit your limit · resets 3pm")
        self.assertIn("d", roleseats.out_today_names(self.root))
        self.assertIn("claude-code", roleseats.helpers_out(self.root))
        self.assertTrue(any("usage limit reached" in l for l in res.lines))  # the fixed line the goal loop reads
        self.assertNotIn("d", roleseats.out_today_names(self.root, now=time.time() + 40 * 86400))  # back after the return time

    def test_the_old_text_with_an_epoch_marks_it_until_that_time(self):
        self.build_claude()
        epoch = int(time.time()) + 2 * 3600
        self.run_text("Claude AI usage limit reached|%d" % epoch)
        self.assertEqual(roleseats.read_until(self.root, roleseats.LIMIT_FILE, "names").get("d"), epoch)
        self.assertEqual(roleseats.read_until(self.root, roleseats.HELPER_FILE, "helpers").get("claude-code"), epoch)

    def test_another_failure_of_claude_code_marks_nothing(self):
        self.build_claude()
        self.run_text("network is down")
        self.assertNotIn("d", roleseats.out_today_names(self.root))
        self.assertEqual(roleseats.helpers_out(self.root), set())

    def test_a_good_run_that_prints_the_words_marks_nothing(self):
        self.build_claude()
        self.run_text("You've hit your limit", code=0)
        self.assertNotIn("d", roleseats.out_today_names(self.root))


class ClaudeDrawTests(Planted):
    def test_every_role_draw_skips_every_claude_code_agent_until_the_return_time(self):
        from umwayi import modelturn
        epoch = int(time.time()) + 3 * 3600
        modelturn.note_usage_limit(self.root, "r-claude-code", roleseats.today(), platform="claude-code", text="reset at %d" % epoch)
        modelturn.note_helper_limit(self.root, "claude-code", text="reset at %d" % epoch)
        for kind in ("builder", "tester", "guide"):
            self.assertFalse(any(self.plat[n] == "claude-code" for n in roleseats.eligible(self.root, kind)), kind)
        back = epoch + 5
        self.assertIn("r-claude-code", roleseats.out_today(self.root, now=time.time()))
        self.assertFalse({n for n in roleseats.out_today(self.root, now=back) if self.plat[n] == "claude-code"})


if __name__ == "__main__":
    unittest.main()
