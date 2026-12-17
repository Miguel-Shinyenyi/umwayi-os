"""The shadow run record: task id, pull request, checks, merge result and stop cause, always all five keys."""
import json
import tempfile
import unittest
from pathlib import Path

from deploy import shadow, shadow_report

OK_CHECK = {"workflowName": "tests", "name": "result", "status": "COMPLETED", "conclusion": "SUCCESS"}
BAD_CHECK = {"workflowName": "tests", "name": "result", "status": "COMPLETED", "conclusion": "FAILURE"}


class RunRecordTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / "run.jsonl"

    def rows(self):
        return [json.loads(x) for x in self.file.read_text(encoding="utf-8").splitlines()]

    def test_row_has_task_id_pr_checks_merge_result_and_stop_cause(self):
        shadow_report.append_run_record(self.file, "G-0328-T-01", 482, [OK_CHECK], True, "done")
        self.assertEqual(self.rows(), [{"task_id": "G-0328-T-01", "pr": 482, "checks": "green",
                                        "merge_result": "merged", "stop_cause": "done"}])

    def test_failed_checks_and_not_merged(self):
        row = shadow_report.run_record("T", 3, [BAD_CHECK], False, "ci_red")
        self.assertEqual((row["checks"], row["merge_result"]), ("red", "not_merged"))

    def test_missing_checks_and_stop_cause_are_explicit_empty_values(self):
        shadow_report.append_run_record(self.file, "G-0328-T-01", 5)
        row = self.rows()[0]
        self.assertEqual(sorted(row), sorted(shadow_report.RUN_KEYS))
        self.assertEqual(row["checks"], "")
        self.assertEqual(row["stop_cause"], "")
        self.assertEqual(row["merge_result"], "")

    def test_none_and_junk_values_stay_keys(self):
        row = shadow_report.run_record(None, "x", 7, None, 9)
        self.assertEqual(row, {"task_id": "", "pr": None, "checks": "", "merge_result": "", "stop_cause": ""})

    def test_every_append_is_one_line(self):
        shadow_report.append_run_record(self.file, "A", 1)
        shadow_report.append_run_record(self.file, "B", 2)
        self.assertEqual([r["task_id"] for r in self.rows()], ["A", "B"])

    def test_shadow_module_offers_the_writer(self):
        self.assertIs(shadow.append_run_record, shadow_report.append_run_record)


if __name__ == "__main__":
    unittest.main()
