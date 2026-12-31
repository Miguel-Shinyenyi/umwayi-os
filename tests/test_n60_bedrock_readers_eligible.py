"""n60 (e2e61: the six Bedrock reader rows were left out of the judge roster and named `not_eligible`).

`roleseats._eligible` and `pool_counts` asked the probe record of the platform CLI `opencode` for a row on `amazon-bedrock` (CLI `bedrock-opencode`), so the
not working record of `opencode` closed the Bedrock readers. Real functions on a planted root (agents.load planted as in the n56 tests): a session probe
record, the owner switch `bedrock-judges`; no helper, no network."""
import json
import time
import unittest
from pathlib import Path
from unittest import mock

from deploy import shadow
from umwayi import roleseats
from tests import test_n56_bedrock_judges as n56

row = n56.row
ROWS = [row("u-claude", "claude-code"), row("u-opencode", "opencode", "opencode", "opencode/x"),
        row("u-opencode-build", "opencode", "opencode", "opencode/y"),
        row("u-bedrock-read-a", "opencode", "amazon-bedrock", n56.CHEAP, read_only=True),
        row("u-bedrock-read-b", "opencode", "amazon-bedrock", "amazon-bedrock/qwen.qwen3-coder-next", read_only=True),
        row("u-bedrock-build", "opencode", "amazon-bedrock", n56.CHEAP, read_only=False)]
READERS = ["u-bedrock-read-a", "u-bedrock-read-b"]


class Base(n56.Base):
    def setUp(self):
        super().setUp()
        self.rows = list(ROWS)
        self.switch("1")

    def probe(self, _age=0, **clis):
        day = time.strftime("%Y-%m-%d", time.gmtime(time.time() - _age * 86400))
        p = Path(self.root, ".umwayi", "session-probe.json")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({c: {"ok": ok, "day": day} for c, ok in clis.items()}), encoding="utf-8")

    def roster(self):
        return shadow.judge_roster(self.root, ["u-claude"])


class Stale(Base):
    """e2e61: 25 of 51 agents were `not_working` for the CLI opencode on a record nobody refreshed (no session probe ran in the slice)."""

    def test_an_old_not_working_record_closes_nobody(self):
        self.probe(_age=20, opencode=False)
        drawn, total, why = roleseats.pool_counts(self.root, "builder", {})
        self.assertFalse(why.get("not_working"))

    def test_todays_not_working_record_still_closes(self):
        self.probe(opencode=False)
        drawn, total, why = roleseats.pool_counts(self.root, "builder", {})
        self.assertTrue(why.get("not_working"))

    def test_the_record_words_name_cli_day_and_reason(self):
        from umwayi import probecount
        self.probe(opencode=False)
        self.assertIn("session probe, day " + time.strftime("%Y-%m-%d", time.gmtime()) + ", did not work", probecount.record_words(self.root, "opencode"))
        self.probe(_age=20, opencode=False)
        self.assertEqual(probecount.record_words(self.root, "opencode"), "")

    def test_the_log_line_names_the_record_once_per_slice(self):
        self.probe(opencode=False)
        said = []
        with mock.patch.object(shadow, "_say_line", said.append), mock.patch("deploy.judgeslice.said_once", lambda root, key: True):
            shadow._say_left_out(self.root, shadow.roster_left_out(self.root, self.roster()))
        self.assertTrue([x for x in said if x.startswith("Judge roster: CLI opencode is not working by its probe record: session probe, day ")], said)


class Readers(Base):
    def test_a_not_working_opencode_record_does_not_close_the_bedrock_readers(self):
        self.probe(opencode=False)
        got = self.judges()
        for n in READERS:
            self.assertIn(n, got)
            self.assertIn(n, self.roster())
        self.assertNotIn("u-opencode", got)
        self.assertNotIn("u-opencode-build", got)
        self.assertEqual(self.out()["u-opencode"], "not_working")

    def test_a_not_working_bedrock_record_closes_only_the_bedrock_rows(self):
        self.probe(**{"bedrock-opencode": False})
        got = self.judges()
        self.assertIn("u-opencode", got)
        for n in READERS:
            self.assertNotIn(n, got)
            self.assertEqual(self.out()[n], "not_working")

    def test_the_pool_count_reads_the_same_key(self):
        self.probe(opencode=False)
        drawn, total, why = roleseats.pool_counts(self.root, "judge", {})
        self.assertEqual(why.get("not_working"), 2)  # u-opencode and u-opencode-build only

    def test_switch_off_is_still_cli_off(self):
        self.switch("0")
        self.probe(opencode=False)
        for n in READERS:
            self.assertNotIn(n, self.judges())
            self.assertEqual(self.out()[n], "cli_off")

    def test_every_agent_is_in_the_roster_or_has_a_word_other_than_not_eligible(self):
        for probe in ({}, {"opencode": False}, {"bedrock-opencode": False}, {"opencode": False, "bedrock-opencode": False}):
            self.probe(**probe)
            roster = self.roster()
            out = shadow.roster_left_out(self.root, roster)
            for a in ROWS:
                self.assertTrue(a.name in roster or a.name in out, (probe, a.name))
                self.assertNotIn(out.get(a.name), ("not_eligible",), (probe, a.name))
            self.assertNotIn("not_eligible", out.values())

    def test_cli_route_keys(self):
        self.assertEqual(roleseats.cli_route("opencode", "amazon-bedrock")[0], "bedrock-opencode")
        self.assertEqual(roleseats.cli_route("opencode", "opencode")[0], "opencode")
        self.assertEqual(roleseats.cli_route("bedrock", None)[1], "bedrock")  # a platform that is a route keeps it
        self.assertIsNone(roleseats.cli_route("opencode", "amazon-bedrock")[1])


if __name__ == "__main__":
    unittest.main()
