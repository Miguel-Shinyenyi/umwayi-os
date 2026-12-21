"""G-0396 (owner, 2026-12-21: pause all limits while testing): the switch `limits_paused` is ON by default. On, the Boot daily
ceiling is counted and printed and not enforced. The kill switch, the stop flag and one try per slice still hold. Fakes only."""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import boot, container, snapshot
from tests.test_g0343_first_goal_bootstrap import Fakes, TODAY
from umwayi import switches


def set_count(f, text):
    path = Path(f.root) / ".umwayi" / f"boot-count-{TODAY}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="ascii")


class BootTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-boot96-")
        self.addCleanup(tmp.cleanup)
        self.f = Fakes(tmp.name)
        self.told = []

    def kw(self, **over):
        return self.f.kwargs(tell=lambda root, today, text, environ: self.told.append(text), **over)

    def test_paused_a_count_at_the_ceiling_still_starts_and_says_so(self):
        set_count(self.f, f"{boot.BOOT_STARTS_PER_DAY}\n")
        self.assertTrue(boot.step(**self.kw(environ={boot.ENV_PAUSED: "1"})))
        text = "\n".join(self.f.out)
        self.assertIn("is paused by the owner (limits_paused)", text)
        self.assertIn(f"{boot.BOOT_STARTS_PER_DAY} of {boot.BOOT_STARTS_PER_DAY} starts today", text)
        self.assertEqual(self.told, [])
        counted = (Path(self.f.root) / ".umwayi" / f"boot-count-{TODAY}").read_text(encoding="ascii").strip()
        self.assertEqual(counted, str(boot.BOOT_STARTS_PER_DAY + 1))  # still counted

    def test_not_paused_the_ceiling_holds_as_before(self):
        set_count(self.f, f"{boot.BOOT_STARTS_PER_DAY}\n")
        self.assertFalse(boot.step(**self.kw(environ={boot.ENV_PAUSED: "0"})))
        self.assertIn("daily ceiling", "\n".join(self.f.out))
        self.assertEqual(len(self.told), 1)

    def test_paused_an_unreadable_counter_still_skips(self):
        set_count(self.f, "not a number\n")
        self.assertFalse(boot.step(**self.kw(environ={boot.ENV_PAUSED: "1"})))
        self.assertIn(boot.LINE_SKIP_COUNT, self.f.out)

    def test_paused_the_kill_switch_and_the_stop_flag_still_stop_it(self):
        set_count(self.f, f"{boot.BOOT_STARTS_PER_DAY}\n")
        self.assertFalse(boot.step(**self.kw(environ={boot.ENV_PAUSED: "1"}, kill_stopped=True)))
        self.assertFalse(boot.step(**self.kw(environ={boot.ENV_PAUSED: "1"}, stop_asked=True)))
        self.assertEqual([c for c in self.f.calls if c[0] == "start"], [])

    def test_paused_a_goal_in_play_still_blocks(self):
        set_count(self.f, f"{boot.BOOT_STARTS_PER_DAY}\n")
        self.assertFalse(boot.step(**self.kw(environ={boot.ENV_PAUSED: "1"}, no_goal=lambda root: False)))


class SwitchTests(unittest.TestCase):
    def setUp(self):
        self.store = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.store, ignore_errors=True))
        self.project = mock.Mock(id="self")

    def test_the_default_is_on(self):
        self.assertTrue(container.switch_states(self.project, self.store, {})[switches.LIMITS_NAME])
        self.assertTrue(switches.limits_paused({}, ""))

    def test_the_owner_command_names_it_and_off_and_on_are_kept_as_words(self):
        self.assertIn("limits_paused", container.switches_names())
        lines = []
        self.assertEqual(container.switch_set(self.project, self.store, "limits_paused", False, out=lines.append)["exit"], 0)
        self.assertIn("switch limits_paused is now off", lines[0])
        self.assertEqual(snapshot.limits_word(self.store), "off")
        self.assertFalse(container.switch_states(self.project, self.store, {})[switches.LIMITS_NAME])
        container.switch_set(self.project, self.store, "limits_paused", True, out=lines.append)
        self.assertRegex(snapshot.limits_word(self.store), r"^on \d{4}-\d\d-\d\d$")  # G-0399: the day it was set is kept
        self.assertTrue(container.switch_states(self.project, self.store, {})[switches.LIMITS_NAME])

    def test_the_environment_word_wins_both_ways(self):
        self.assertFalse(switches.limits_paused({switches.LIMITS_ENV: "0"}, "on"))
        self.assertTrue(switches.limits_paused({switches.LIMITS_ENV: "1"}, "off"))

    def test_the_first_line_shows_it_only_while_on(self):
        self.assertIn("limits_paused on", switches.first_line({switches.LIMITS_NAME: True}))
        self.assertNotIn("limits_paused", switches.first_line({switches.LIMITS_NAME: False}))
        self.assertEqual(switches.first_line({}), "Switches: session_probe off, model_rows off, seed_goal off, seed_queue off")

    def test_the_line_names_the_command_to_return_the_limits(self):
        self.assertIn("switch self limits_paused off", switches.LINE_LIMITS_ON % "self")
        self.assertNotIn("—", switches.LINE_LIMITS_ON)

    def test_a_missing_store_reads_as_no_word(self):
        self.assertEqual(snapshot.limits_word(None), "")
        self.assertEqual(snapshot.limits_word(self.store + "/nothing"), "")


class DocsTests(unittest.TestCase):
    def test_the_docs_say_what_is_paused_and_what_is_not(self):
        text = Path(boot.__file__).resolve().parent.parent.joinpath("docs-parts", "known-limits", "G-0367-seed-main-goal.md").read_text(encoding="utf-8")
        self.assertIn("limits_paused", text)
        self.assertIn("every 6 hours", text)


if __name__ == "__main__":
    unittest.main()
