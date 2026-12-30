"""G-0534 (owner, 2026-12-23): TEST MODE (`UMWAYI_TEST_MODE=1`) lifts the daily rate counters only. Real code, no network."""
import ast
import io
import tempfile
import unittest
from pathlib import Path

from deploy import autocount, boot, shadow, testmode
from tests.test_g0386_boot_ceiling import Fakes, set_count
from tests.test_g0386_boot_ceiling import TODAY

ON = {"UMWAYI_TEST_MODE": "1"}
ROOT = Path(__file__).resolve().parents[1]


class SwitchTests(unittest.TestCase):
    def test_only_the_exact_value_one_turns_it_on(self):
        self.assertTrue(testmode.on(ON))
        for bad in ("", "0", "true", "yes", " 1", "1 ", "01", "11"):
            self.assertFalse(testmode.on({"UMWAYI_TEST_MODE": bad}), bad)
        self.assertFalse(testmode.on({}))

    def test_ceilings_keep_their_constants_without_the_word(self):
        for env in ({}, {"UMWAYI_TEST_MODE": "2"}, {"UMWAYI_TEST_MODE": "true"}):
            self.assertEqual(autocount.ceiling(env), autocount.HARD_PER_DAY)
            self.assertEqual(boot.ceiling(env), boot.BOOT_STARTS_PER_DAY)
            self.assertEqual(boot.hard_stop(env), boot.BOOT_HARD_STOP_PER_DAY)
            self.assertEqual(testmode.ceiling(3, env), 3)
        self.assertEqual((autocount.HARD_PER_DAY, boot.BOOT_STARTS_PER_DAY, boot.BOOT_HARD_STOP_PER_DAY), (12, 6, 12))

    def test_ceilings_lift_with_the_word(self):
        for value in (autocount.ceiling(ON), boot.ceiling(ON), boot.hard_stop(ON), testmode.ceiling(3, ON)):
            self.assertEqual(value, 10 ** 6)

    def test_the_line_names_the_counters_and_says_safety_is_unchanged(self):
        self.assertTrue(testmode.LINE.startswith("TEST MODE: daily rate counters are lifted ("))
        self.assertTrue(testmode.LINE.endswith("Safety rules are unchanged."))
        self.assertNotIn("—", testmode.LINE)

    def test_the_scheduled_path_never_sets_the_word(self):
        text = (ROOT / "deploy" / "modal_projects.py").read_text(encoding="utf-8")
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "run":
                self.assertEqual([a.arg for a in node.args.args], ["slice_s", "test_mode", "run_commit"])  # n55: the commit word is no test mode
                self.assertEqual([ast.unparse(d) for d in node.args.defaults], ["SLICE_S", "False", "RUN_COMMIT"])
            if isinstance(node, ast.FunctionDef) and node.name == "once":
                self.assertEqual([ast.unparse(d) for d in node.args.defaults], ["1800", "False"])
        self.assertNotIn("UMWAYI_TEST_MODE", text)
        from deploy import container
        self.assertNotIn(testmode.ENV, container.PASSED_ON)


class AutocountTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))

    def test_held_at_twelve_without_the_word_and_never_below_the_lifted_ceiling_with_it(self):
        for _ in range(12):
            self.assertTrue(autocount.raise_count(self.root, "2026-12-23"))
        said = []
        self.assertFalse(autocount.allowed(self.root, said.append, "2026-12-23", {}))
        self.assertIn("hard stop of 12", said[0])
        said = []
        self.assertTrue(autocount.allowed(self.root, said.append, "2026-12-23", ON))
        self.assertEqual(said, [], "LINE_HELD never fires below the lifted ceiling")
        self.assertTrue(autocount.raise_count(self.root, "2026-12-23"), "the counter file still increments")
        self.assertEqual(autocount.read_count(self.root, "2026-12-23"), 13)
        line = autocount.today_line(self.root, "2026-12-23", ON)
        self.assertIn("13 of 1000000", line)
        self.assertIn("13 of 12", autocount.today_line(self.root, "2026-12-23", {}))

    def test_an_unreadable_counter_still_holds_in_test_mode(self):
        path = Path(self.root) / ".umwayi"
        path.mkdir()
        (path / "auto-count-2026-12-23").write_text("many\n", encoding="ascii")
        said = []
        self.assertFalse(autocount.allowed(self.root, said.append, "2026-12-23", ON))


class BootTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0534-")
        self.addCleanup(tmp.cleanup)
        self.f = Fakes(tmp.name)
        self.told = []

    def kw(self, **over):
        return self.f.kwargs(tell=lambda root, today, text, environ: self.told.append(text), **over)

    def starts(self):
        return [c for c in self.f.calls if c[0] == "start"]

    def test_six_starts_stop_boot_and_test_mode_goes_on_and_still_counts(self):
        set_count(self.f, "6\n")
        self.assertFalse(boot.step(**self.kw()))
        self.assertEqual(self.starts(), [])
        self.assertTrue(boot.step(**self.kw(environ=ON)))
        self.assertEqual(len(self.starts()), 1)
        self.assertEqual(boot.read_count(self.f.root, TODAY), 7)
        self.assertIn("7 of 1000000 starts", boot.today_line(self.f.root, TODAY, ON))

    def test_the_hard_stop_of_twelve_is_lifted_only_in_test_mode(self):
        set_count(self.f, "12\n")
        self.assertFalse(boot.step(**self.kw(environ={"UMWAYI_LIMITS_PAUSED": "1"})))
        self.assertTrue(boot.step(**self.kw(environ=dict(ON, UMWAYI_LIMITS_PAUSED="1"))))

    def test_the_kill_switch_and_the_stop_flag_still_hold_in_test_mode(self):
        self.assertFalse(boot.step(**self.kw(environ=ON, kill_stopped=True)))
        self.assertFalse(boot.step(**self.kw(environ=ON, stop_asked=True)))


class OtherCounterTests(unittest.TestCase):
    def test_the_silent_ask_cap_lifts_only_in_test_mode(self):
        votes = Path(tempfile.mkdtemp()) / "votes.jsonl"
        head = "a" * 40
        row = {"pr": 7, "head": head, "day": shadow._today(), "votes": [None, None], "judges": ["x", "y"]}
        import json
        votes.write_text("\n".join(json.dumps(dict(row)) for _ in range(3)) + "\n", encoding="utf-8")
        self.assertFalse(shadow.retry_due(votes, 7, head, True, environ={}))
        self.assertTrue(shadow.retry_due(votes, 7, head, True, environ=ON))


if __name__ == "__main__":
    unittest.main()
