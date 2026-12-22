"""G-0386 (owner, 2026-12-21): Boot makes at most 6 goal starts a day, whatever open mode, DAY_LIMIT and the cap say.

Q-1122 (the hard ceiling and its one notify a day), Q-1123 (`Boot today: T of N starts, U UU planned`), Q-1124 (the docs name
DAY_LIMIT and the ceiling constant), Q-1139 (the lease lines say until when). Fakes only: no helper runs, no goal command
starts, no message is sent."""
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import boot, container, driver, first_goal, snapshot
from tests.test_g0343_first_goal_bootstrap import Fakes, TODAY

ROOT = Path(__file__).resolve().parent.parent


def count_file(f):
    return Path(f.root) / ".umwayi" / f"boot-count-{TODAY}"


def set_count(f, text):
    path = count_file(f)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="ascii")


class CeilingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-boot86-")
        self.addCleanup(tmp.cleanup)
        self.f = Fakes(tmp.name)
        self.told = []

    def kw(self, **over):
        return self.f.kwargs(tell=lambda root, today, text, environ: self.told.append(text), **over)

    def starts(self):
        return [c for c in self.f.calls if c[0] == "start"]

    def test_the_constant_is_a_whole_number_from_1_to_24_and_says_who_decided_it(self):
        self.assertIsInstance(boot.BOOT_STARTS_PER_DAY, int)
        self.assertNotIsInstance(boot.BOOT_STARTS_PER_DAY, bool)
        self.assertTrue(1 <= boot.BOOT_STARTS_PER_DAY <= 24)
        self.assertEqual(boot.BOOT_STARTS_PER_DAY, 6)
        text = Path(boot.__file__).read_text(encoding="utf-8")
        self.assertIn("The owner, 2026-12-21", text)

    def test_below_the_ceiling_it_starts_and_raises_the_counter(self):
        set_count(self.f, "5\n")
        self.assertTrue(boot.step(**self.kw()))
        self.assertEqual(len(self.starts()), 1)
        self.assertEqual(count_file(self.f).read_text(encoding="ascii").strip(), "6")
        self.assertEqual(self.told, [])

    def test_the_first_start_of_a_day_makes_the_file_with_a_one(self):
        self.assertTrue(boot.step(**self.kw()))
        self.assertEqual(count_file(self.f).read_text(encoding="ascii").strip(), "1")

    def test_at_the_ceiling_it_skips_with_the_fixed_line_and_tells_the_owner(self):
        set_count(self.f, "6\n")
        self.assertFalse(boot.step(**self.kw()))
        self.assertEqual(self.starts(), [])
        self.assertEqual(self.f.out, ["Boot: skipped, the daily ceiling of 6 goal starts is reached (resets at 00:00 UTC); "
                                      "lower or raise it in deploy/boot.py BOOT_STARTS_PER_DAY."])
        self.assertEqual(self.told, ["Boot ceiling of 6 goal starts reached today."])

    def test_open_mode_and_the_off_day_limit_and_a_big_cap_do_not_lift_it(self):
        set_count(self.f, "6\n")
        self.assertIs(boot.DAY_LIMIT, False)
        self.assertFalse(boot.step(**self.kw(open_mode=lambda root: True, spent_uu=0, daily_cap_uu=10 ** 6)))
        self.assertEqual(self.starts(), [])

    def test_a_failed_plan_still_counts(self):
        self.f.run = lambda argv: self.f.goals.append("G-0001") or 2
        kw = self.kw()
        kw["run"] = self.f.run
        self.assertTrue(boot.step(**kw))
        self.assertEqual(count_file(self.f).read_text(encoding="ascii").strip(), "1")

    def test_removing_the_day_marker_for_an_unplanned_goal_does_not_lower_the_count(self):
        kw = self.kw()
        kw["run"] = lambda argv: self.f.goals.append("G-0001") or 2
        boot.step(**kw)
        self.assertFalse((Path(self.f.root) / ".umwayi" / f"boot-{TODAY}").exists())
        self.assertEqual(count_file(self.f).read_text(encoding="ascii").strip(), "1")

    def test_an_unreadable_counter_counts_as_reached_and_says_so(self):
        set_count(self.f, "not a number\n")
        self.assertFalse(boot.step(**self.kw()))
        self.assertEqual(self.starts(), [])
        self.assertEqual(self.f.out, [boot.LINE_SKIP_COUNT])
        self.assertIsNone(boot.read_count(self.f.root, TODAY))

    def test_a_counter_that_cannot_be_written_stops_the_start(self):
        with mock.patch.object(boot, "raise_count", return_value=False):
            self.assertFalse(boot.step(**self.kw()))
        self.assertEqual(self.starts(), [])
        self.assertIn(boot.LINE_SKIP_COUNT, self.f.out)

    def test_the_word_can_lower_the_ceiling_but_never_raise_it(self):
        self.assertEqual(boot.ceiling({}), 6)
        self.assertEqual(boot.ceiling({"UMWAYI_BOOT_PER_DAY": "2"}), 2)
        self.assertEqual(boot.ceiling({"UMWAYI_BOOT_PER_DAY": "0"}), 0)
        self.assertEqual(boot.ceiling({"UMWAYI_BOOT_PER_DAY": "7"}), 6)
        self.assertEqual(boot.ceiling({"UMWAYI_BOOT_PER_DAY": "-1"}), 6)
        self.assertEqual(boot.ceiling({"UMWAYI_BOOT_PER_DAY": "many"}), 6)
        self.assertEqual(boot.ceiling({"UMWAYI_BOOT_PER_DAY": ""}), 6)

    def test_zero_means_no_start(self):
        self.assertFalse(boot.step(**self.kw(environ={"UMWAYI_BOOT_PER_DAY": "0"})))
        self.assertEqual(self.starts(), [])

    def test_the_owner_is_told_once_a_day(self):
        set_count(self.f, "6\n")
        flag_told = []
        with mock.patch("deploy.notify.send", side_effect=lambda *a, **k: flag_told.append(a[0].text) or True):
            boot.step(**self.f.kwargs())
            boot.step(**self.f.kwargs())
        self.assertEqual(flag_told, ["Boot ceiling of 6 goal starts reached today."])
        self.assertTrue((Path(self.f.root) / ".umwayi" / f"boot-ceiling-told-{TODAY}").exists())

    def test_the_message_is_safe_for_the_notify_module(self):
        from deploy import notify
        self.assertTrue(notify.safe(boot.TEXT_CEILING.format(n=6)))

    def test_an_old_boot_zero_still_skips_and_the_ceiling_does_not_speak_then(self):
        self.assertFalse(boot.step(**self.kw(environ={"UMWAYI_BOOT": "0"})))
        self.assertEqual(self.starts(), [])
        self.assertEqual(self.f.out, [])
        self.assertEqual(self.told, [])

    def test_the_six_starts_of_a_day_are_the_most(self):
        started = 0
        for _ in range(9):
            self.f.goals.clear()
            if boot.step(**self.kw()):
                started += 1
        self.assertEqual(started, 6)


class TodayLineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-boot86b-")
        self.addCleanup(tmp.cleanup)
        self.f = Fakes(tmp.name)

    def test_the_line_has_the_count_the_ceiling_and_the_planned_uu(self):
        set_count(self.f, "3\n")
        self.assertEqual(boot.today_line(self.f.root, TODAY, {}), f"Boot today: 3 of 6 starts, {3 * first_goal.PLAN_UU} UU planned")

    def test_no_file_is_a_zero(self):
        self.assertEqual(boot.today_line(self.f.root, TODAY, {}), "Boot today: 0 of 6 starts, 0 UU planned")

    def test_the_word_that_lowers_the_ceiling_shows(self):
        self.assertIn("0 of 2 starts", boot.today_line(self.f.root, TODAY, {"UMWAYI_BOOT_PER_DAY": "2"}))

    def test_an_unreadable_counter_says_so(self):
        set_count(self.f, "x\n")
        self.assertIn("could not be read", boot.today_line(self.f.root, TODAY, {}))

    def test_the_driver_prints_it_with_the_project_id(self):
        lines = []
        fake = SimpleNamespace(p=SimpleNamespace(id="toy"), root=self.f.root, today=lambda: TODAY, environ={}, out=lines.append)
        driver.Driver.print_boot_today(fake)
        self.assertEqual(lines, ["[toy] Automatic answers today: 0 of 12", "[toy] Boot today: 0 of 6 starts, 0 UU planned"])  # G-0459: the count goes first

    def test_a_fault_prints_nothing_and_raises_nothing(self):
        lines = []
        fake = SimpleNamespace(p=SimpleNamespace(id="toy"), root=self.f.root, today=lambda: 1 / 0, environ={}, out=lines.append)
        driver.Driver.print_boot_today(fake)
        self.assertEqual(lines, [])


class LeaseLineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-boot86c-")
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name)

    def test_lease_end_reads_only_the_number(self):
        self.assertIsNone(snapshot.lease_end(self.store))
        (self.store / snapshot.LEASE).write_text("1797830410\n", encoding="ascii")
        self.assertEqual(snapshot.lease_end(self.store), 1797830410)
        (self.store / snapshot.LEASE).write_text("not a number", encoding="ascii")
        self.assertIsNone(snapshot.lease_end(self.store))

    def test_a_short_lease_says_until_when_and_nothing_else(self):
        (self.store / snapshot.LEASE).write_text("1797830410\n", encoding="ascii")
        words = container.lease_words(self.store, 1797830410 - 3000)
        self.assertEqual(words, " until 2026-12-21T05:20:10Z")

    def test_a_lease_more_than_four_hours_away_says_it_comes_from_a_slice(self):
        (self.store / snapshot.LEASE).write_text("1797830410\n", encoding="ascii")
        words = container.lease_words(self.store, 1797830410 - 18692)
        self.assertTrue(words.startswith(" until 2026-12-21T05:20:10Z; that is longer than a shell holds it"))
        self.assertIn("a fresh shell opened after the slice ends reads the Volume again", words)

    def test_no_readable_lease_adds_nothing(self):
        self.assertEqual(container.lease_words(self.store, time.time()), "")

    def test_a_store_that_is_not_a_path_never_raises(self):
        """The run_slice tests pass a Mock as the store: `Path(Mock)` is a TypeError, and the lease line must still print."""
        from unittest import mock
        self.assertIsNone(snapshot.lease_end(mock.Mock()))
        self.assertIsNone(snapshot.lease_end(None))
        self.assertEqual(container.lease_words(mock.Mock(), time.time()), "")
        self.assertEqual(container.lease_words(None, time.time()), "")
        self.assertEqual(container.lease_words(self.store, "not a time"), "")

    def test_both_lease_lines_carry_the_words(self):
        (self.store / snapshot.LEASE).write_text(str(int(time.time()) + 600) + "\n", encoding="ascii")
        project = SimpleNamespace(id="toy", home="/nonexistent", enabled=True)
        lines = []
        result = container.open_shell(project, str(self.store), out=lines.append)
        self.assertEqual(result["why"], "lease_held")
        self.assertRegex(lines[0], r"another container holds the lease until \d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ \(a slice is running\)")
        text = Path(container.__file__).read_text(encoding="utf-8")
        self.assertIn("another container holds the lease{lease_words(store, now())}. Nothing was done.", text)


class DocsTests(unittest.TestCase):
    def test_the_known_limits_name_the_day_limit_and_the_ceiling_constant(self):
        part = (ROOT / "docs-parts" / "known-limits" / "G-0367-seed-main-goal.md").read_text(encoding="utf-8")
        generated = (ROOT / "docs" / "KNOWN-LIMITS.md").read_text(encoding="utf-8")
        for text in (part, generated):
            self.assertIn("DAY_LIMIT", text)
            self.assertIn("BOOT_STARTS_PER_DAY", text)
        self.assertIn("UMWAYI_BOOT_PER_DAY", generated)


if __name__ == "__main__":
    unittest.main()
