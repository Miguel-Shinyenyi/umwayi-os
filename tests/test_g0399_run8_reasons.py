"""G-0399 (Q-1148, Q-1152, Q-1157, Q-1159; guide G-0356 points 1 and 5): the limits pause ends by itself, a hard stop it cannot lift,
the reason of each failed warm up, the names the Claude gate would get, and the session create count. Fakes only."""
import datetime
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import boot, container, snapshot
from tests.test_g0343_first_goal_bootstrap import Fakes, TODAY
from umwayi import orient, switches

D = datetime.date


class ExpiryTests(unittest.TestCase):
    def test_no_file_is_on_for_three_days_from_today_and_asks_to_keep_the_day(self):
        st = switches.limits_state({}, "", D(2026, 12, 21))
        self.assertTrue(st["paused"])
        self.assertEqual(st["until"], D(2026, 12, 23))
        self.assertEqual(st["set_day"], D(2026, 12, 21))

    def test_the_last_paused_day_is_the_third_day_and_the_next_day_it_has_ended(self):
        word = "on 2026-12-21"
        self.assertTrue(switches.limits_state({}, word, D(2026, 12, 23))["paused"])
        st = switches.limits_state({}, word, D(2026, 12, 24))
        self.assertFalse(st["paused"])
        self.assertTrue(st["ended"])

    def test_off_never_ends_again(self):
        st = switches.limits_state({}, "off", D(2026, 12, 30))
        self.assertEqual((st["paused"], st["ended"]), (False, False))

    def test_the_environment_until_can_lower_and_is_capped_at_fourteen_days(self):
        lower = switches.limits_state({switches.LIMITS_UNTIL_ENV: "2026-12-22"}, "on 2026-12-21", D(2026, 12, 21))
        self.assertEqual(lower["until"], D(2026, 12, 22))
        far = switches.limits_state({switches.LIMITS_UNTIL_ENV: "2030-01-01"}, "on 2026-12-21", D(2026, 12, 21))
        self.assertEqual(far["until"], D(2027, 1, 4))
        junk = switches.limits_state({switches.LIMITS_UNTIL_ENV: "tomorrow"}, "on 2026-12-21", D(2026, 12, 21))
        self.assertEqual(junk["until"], D(2026, 12, 23))

    def test_the_environment_words_zero_and_one_still_win(self):
        self.assertFalse(switches.limits_state({switches.LIMITS_ENV: "0"}, "on 2026-12-21", D(2026, 12, 21))["paused"])
        self.assertTrue(switches.limits_state({switches.LIMITS_ENV: "1"}, "off", D(2026, 12, 21))["paused"])

    def test_the_first_line_says_limits_paused_until_the_date(self):
        text = switches.first_line({switches.LIMITS_NAME: True}, "2026-12-23")
        self.assertIn("LIMITS PAUSED until 2026-12-23", text)
        self.assertNotIn("LIMITS PAUSED", switches.first_line({switches.LIMITS_NAME: False}, "2026-12-23"))

    def test_the_ended_line_names_the_command_to_pause_again(self):
        self.assertIn("switch self limits_paused on", switches.LINE_LIMITS_ENDED % (3, "self"))
        self.assertNotIn("—", switches.LINE_LIMITS_ENDED)


class PersistTests(unittest.TestCase):
    def setUp(self):
        self.store = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.store, ignore_errors=True))

    def test_the_first_slice_keeps_the_day_and_a_later_one_reads_it(self):
        first = container.limits_status(self.store, {}, persist=True)
        self.assertTrue(first["paused"])
        self.assertRegex(snapshot.limits_word(self.store), r"^on \d{4}-\d\d-\d\d$")
        again = container.limits_status(self.store, {}, persist=True)
        self.assertEqual(first["until"], again["until"])

    def test_an_old_day_ends_once_and_then_stays_off(self):
        snapshot.set_switch(self.store, "limits_paused", True, today=D(2020, 1, 1))
        ended = container.limits_status(self.store, {}, persist=True)
        self.assertTrue(ended["ended"])
        self.assertEqual(snapshot.limits_word(self.store), "off")
        later = container.limits_status(self.store, {}, persist=True)
        self.assertEqual((later["paused"], later["ended"]), (False, False))

    def test_the_environment_one_writes_no_file(self):
        container.limits_status(self.store, {switches.LIMITS_ENV: "1"}, persist=True)
        self.assertEqual(snapshot.limits_word(self.store), "")


class HardStopTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-boot99-")
        self.addCleanup(tmp.cleanup)
        self.f = Fakes(tmp.name)
        self.told = []

    def kw(self, **over):
        return self.f.kwargs(tell=lambda root, today, text, environ: self.told.append(text), **over)

    def count(self, n):
        path = Path(self.f.root) / ".umwayi" / f"boot-count-{TODAY}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{n}\n", encoding="ascii")

    def test_paused_the_twelfth_start_is_still_the_last(self):
        self.count(boot.BOOT_HARD_STOP_PER_DAY)
        self.assertFalse(boot.step(**self.kw(environ={boot.ENV_PAUSED: "1"})))
        self.assertIn("Boot: hard stop of 12 starts a day reached; no start", self.f.out)
        self.assertEqual([c for c in self.f.calls if c[0] == "start"], [])
        self.assertEqual(len(self.told), 1)
        self.assertIn("Boot hard stop", self.told[0])

    def test_paused_below_the_hard_stop_the_ceiling_is_still_lifted(self):
        self.count(boot.BOOT_STARTS_PER_DAY)
        self.assertTrue(boot.step(**self.kw(environ={boot.ENV_PAUSED: "1"})))

    def test_no_word_raises_the_hard_stop(self):
        self.count(boot.BOOT_HARD_STOP_PER_DAY)
        self.assertFalse(boot.step(**self.kw(environ={boot.ENV_PAUSED: "1", boot.ENV_PER_DAY: "99"})))
        self.assertEqual(boot.BOOT_HARD_STOP_PER_DAY, 12)

    def test_the_hard_stop_is_told_on_its_own_flag_once_a_day(self):
        root = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        with mock.patch("deploy.notify.send") as send:
            boot._tell_owner(root, "2026-12-21", "Boot ceiling of 6 goal starts reached today.", {})
            boot._tell_owner(root, "2026-12-21", boot.TEXT_HARD_STOP.format(n=12), {})
            boot._tell_owner(root, "2026-12-21", boot.TEXT_HARD_STOP.format(n=12), {})
        self.assertEqual(send.call_count, 2)


class WarmReasonTests(unittest.TestCase):
    def test_each_class_comes_from_fixed_phrases(self):
        self.assertEqual(orient.warm_class(None, [])[0], "timeout")
        self.assertEqual(orient.warm_class(1, ["Gate: agent a refused at check login: not signed in. Sign in"])[0], "not_signed_in")
        self.assertEqual(orient.warm_class(1, ["refusing to resume in workspace /x"])[0], "refused_workspace")
        self.assertEqual(orient.warm_class(1, ["No session or task matched"])[0], "no_session")
        self.assertEqual(orient.warm_class(1, [])[0], "no_answer")
        self.assertEqual(orient.warm_class(2, ["something broke"])[0], "exit_code")
        for cls in ("not_signed_in", "refused_workspace", "no_session", "no_answer", "exit_code", "timeout", "other"):
            self.assertIn(cls, orient.WARM_CLASSES)

    def test_limit_words_are_a_yes_or_no(self):
        self.assertEqual(orient.warm_class(1, ["Usage limit reached"])[1], "yes")
        self.assertEqual(orient.warm_class(1, ["fine"])[1], "no")

    def test_the_line_has_the_facts_and_never_the_reply(self):
        reply = "SECRETWORD should not be copied"
        line = orient.warm_failed_line("u-guide2", 2, [reply + " something broke"], 12.34)
        self.assertEqual(line, "Orientation: warm up failed for u-guide2 (class exit_code, exit 2, 12.3 s, limit words no), "
                               "it will be tried at its next start.")
        self.assertNotIn("SECRETWORD", line)

    def test_a_non_number_exit_shows_none(self):
        self.assertIn("exit none", orient.warm_failed_line("x", None, [], 1.0))


class GateEnvTests(unittest.TestCase):
    def test_names_only_and_the_token_is_not_among_them(self):
        line = container.gate_env_line({"HOME": "/h/SECRETVALUE", "PATH": "/bin", "CLAUDE_CODE_OAUTH_TOKEN": "tok" + "1" * 20})
        self.assertIn("HOME, PATH", line)
        self.assertTrue(line.endswith("CLAUDE_CODE_OAUTH_TOKEN in them: no"))
        self.assertNotIn("SECRETVALUE", line)
        self.assertNotIn("1111", line)

    def test_a_broken_environment_still_gives_one_line(self):
        self.assertTrue(container.gate_env_line(None).startswith("Gate: claude child env names:"))


class CreatesTests(unittest.TestCase):
    def test_per_agent_adds_the_count_to_the_expected_line(self):
        text = switches.expected_line(3, 19, True)
        self.assertTrue(text.endswith(", up to 19 session creates (one per agent name, per_agent mode)"))

    def test_shared_mode_and_no_count_add_nothing(self):
        base = switches.expected_line(3)
        self.assertEqual(switches.expected_line(3, 19, False), base)
        self.assertEqual(switches.expected_line(3, 0, True), base)
        self.assertEqual(switches.expected_line(3, True, True), base)

    def test_the_slice_line_says_a_tester_no_longer_shares_the_builder_session(self):
        self.assertIn("a tester no longer shares the builder's session", switches.CREATES_LINE % 19)

    def test_session_creates_counts_the_agents_of_the_root(self):
        home = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(home, ignore_errors=True))
        work = tempfile.mkdtemp()  # a folder that is neither the root nor above it (on Linux /tmp holds the root, which agents.yaml refuses)
        self.addCleanup(lambda: shutil.rmtree(work, ignore_errors=True))
        project = mock.Mock(home=home)
        root = Path(home) / "root"
        root.mkdir()
        (root / "agents.yaml").write_text("agents:\n  - name: u-a\n    platform: claude-code\n    command: claude\n    workdir: %s\n"
                                          "    max_turns: 5\n    timeout_minutes: 5\n  - name: u-b\n    platform: claude-code\n"
                                          "    command: claude\n    workdir: %s\n    max_turns: 5\n    timeout_minutes: 5\n" % (work, work), encoding="utf-8")
        self.assertEqual(container.session_creates(project, {}), (2, True))
        self.assertEqual(container.session_creates(project, {"UMWAYI_SHARED_SESSIONS": "1"})[1], False)
        self.assertEqual(container.session_creates(mock.Mock(home=home + "/none"), {}), (0, False))


if __name__ == "__main__":
    unittest.main()
