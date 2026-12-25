"""G-0676x: the Aider 400 line of the proxy and the table of seats per helper. Fakes only, no network."""
from __future__ import annotations

import json
import tempfile
import time
import unittest
from unittest import mock

from deploy import bedrockproxy as bp
from tests import test_g0560_bedrock_proxy as base
from umwayi import rolerotation


class NotRetried400(base.ProxyBase):
    def call_400(self, up_status):
        self.up.status, self.up.reply = up_status, json.dumps({"__type": "ValidationException", "message": "bad"}).encode()
        self.call(f"/model/{base.GPT_PATH}/converse")
        for _ in range(100):
            if any("converse " + str(up_status) in t for t in self.logs):
                break
            time.sleep(0.05)
        return "\n".join(self.logs)

    def test_a_400_logs_one_fixed_line_that_it_was_not_retried(self):
        blob = self.call_400(400)
        self.assertEqual(blob.count(bp.NOT_RETRIED_400), 1)
        self.assertIn("status 400", bp.NOT_RETRIED_400)
        self.assertIn("not retried", bp.NOT_RETRIED_400)

    def test_another_status_has_no_such_line(self):
        self.assertNotIn(bp.NOT_RETRIED_400, self.call_400(503))


class SeatTable(unittest.TestCase):
    def test_rows_and_columns_from_the_real_counts(self):
        with tempfile.TemporaryDirectory() as d:
            rolerotation.mark_used(d, "builder", ["opencode", "opencode", "copilot"])
            rolerotation.mark_used(d, "judge", ["muse"])
            lines = rolerotation.table_lines(d)
        self.assertIn("judge", lines[0])
        self.assertIn("guide", lines[0])
        rows = {l.split()[0]: l.split()[1:] for l in lines[1:]}
        self.assertEqual(rows["opencode"], ["0", "0", "2", "0", "0"])
        self.assertEqual(rows["muse"], ["1", "0", "0", "0", "0"])
        self.assertEqual(lines[1].split()[0], "opencode")  # most seats first

    def test_no_seat_gives_no_table_and_rows_are_capped(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(rolerotation.table_lines(d), [])
            rolerotation.mark_used(d, "tester", [f"h{n:02d}" for n in range(14)])
            self.assertEqual(len(rolerotation.table_lines(d)), 1 + rolerotation.TABLE_ROWS)


if __name__ == "__main__":
    unittest.main()
