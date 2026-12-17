"""Shadow runs that needed a person, and the flawless share from recorded evidence."""
import tempfile
import unittest
from pathlib import Path

from deploy import shadow
from deploy import shadow_report


class NeedsPersonTests(unittest.TestCase):
    def test_empty_and_done_need_nobody(self):
        self.assertFalse(shadow.run_needs_person(shadow_report.run_record("G-0328-T-01", 1, "green", True, "")))
        self.assertFalse(shadow.run_needs_person(shadow_report.run_record("G-0328-T-01", 2, "green", True, "done")))

    def test_named_stop_cause_needs_a_person(self):
        self.assertTrue(shadow.run_needs_person(shadow_report.run_record("G-0328-T-01", 3, "red", False, "ask")))
        self.assertTrue(shadow.run_needs_person(shadow_report.run_record("G-0328-T-01", 4, "red", False, "fix_cap")))

    def test_unreadable_row_needs_nobody(self):
        self.assertFalse(shadow.run_needs_person(None))
        self.assertFalse(shadow.run_needs_person("ask"))


class FlawlessShareTests(unittest.TestCase):
    def test_share_is_runs_without_help_over_all_runs(self):
        runs = [
            shadow_report.run_record("A", 1, "green", True, "done"),
            shadow_report.run_record("B", 2, "green", True, ""),
            shadow_report.run_record("C", 3, "red", False, "ask"),
            shadow_report.run_record("D", 4, "red", False, "fix_cap"),
        ]
        self.assertEqual(shadow.flawless_share(runs), 0.5)

    def test_no_runs_means_zero(self):
        self.assertEqual(shadow.flawless_share([]), 0.0)

    def test_all_flawless_means_one(self):
        runs = [shadow_report.run_record("A", 1, "green", True, "done")]
        self.assertEqual(shadow.flawless_share(runs), 1.0)


class HumanCountsTests(unittest.TestCase):
    def test_human_runs_counted_by_stop_cause(self):
        runs = [
            shadow_report.run_record("A", 1, "green", True, "done"),
            shadow_report.run_record("B", 2, "red", False, "ask"),
            shadow_report.run_record("C", 3, "red", False, "ask"),
            shadow_report.run_record("D", 4, "red", False, "fix_cap"),
        ]
        self.assertEqual(shadow.human_needed_counts(runs), {"ask": 2, "fix_cap": 1})

    def test_clean_runs_are_not_counted(self):
        runs = [shadow_report.run_record("A", 1, "green", True, "")]
        self.assertEqual(shadow.human_needed_counts(runs), {})


class ReportRunsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / "runs.jsonl"

    def test_report_reads_recorded_file(self):
        shadow_report.append_run_record(self.file, "G-0328-T-01", 1, "green", True, "done")
        shadow_report.append_run_record(self.file, "G-0328-T-02", 2, "red", False, "ask")
        shadow_report.append_run_record(self.file, "G-0328-T-02", 3, "red", False, "ask")
        lines = shadow.report_runs(self.file)
        text = "\n".join(lines)
        self.assertIn("3 recorded", text)
        self.assertIn("Runs that needed a person: 2.", text)
        self.assertIn("ask: 2", text)
        self.assertIn("flawless share", text)

    def test_missing_file_reports_zero(self):
        lines = shadow.report_runs(Path(self.tmp.name) / "missing.jsonl")
        self.assertEqual(shadow.flawless_share([]), 0.0)
        self.assertIn("0 recorded", "\n".join(lines))


if __name__ == "__main__":
    unittest.main()
