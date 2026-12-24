"""G-0590: the read only Bedrock proxy usage report, on a synthetic usage file (rows as `Proxy.record` writes them). No network, no wall time."""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import bedrockreport, proxylaunch
from umwayi import bedrockgate, units

NOW = 1_766_534_400  # 2026-12-24 00:00:00 UTC
GPT, QWEN, ODD = "openai.gpt-oss-120b-1:0", "qwen.qwen3-coder-next", "vendor.unlisted-1"
ROWS = (
    [{"t": NOW + i, "model": GPT, "op": "converse", "status": 200, "bytes_in": 4000, "bytes_out": 2000, "run": "RUNTOKENLIKEWORD1234567890abcdef"} for i in range(3)]
    + [{"t": NOW + 10, "model": GPT, "op": "converse", "status": 429, "bytes_in": 400, "bytes_out": 0, "run": "r2"},
       {"t": NOW + 11, "model": QWEN, "op": "converse", "status": 502, "bytes_in": 800, "bytes_out": 80, "run": "r2"},
       {"t": NOW + 12, "model": ODD, "op": "converse", "status": 200, "bytes_in": 40_000, "bytes_out": 4_000, "run": "-"}])


def write(folder, rows=ROWS, name="usage.jsonl", extra=""):
    path = Path(folder) / name
    path.write_text("\n".join(json.dumps(r, sort_keys=True) for r in rows) + "\n" + extra, encoding="utf-8")
    return path


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name) / "root"
        self.tmp = Path(self.td.name) / "tmp"
        self.root.mkdir()
        self.tmp.mkdir()
        self.addCleanup(self.td.cleanup)

    def build(self):
        return bedrockreport.build(self.root, self.tmp, now=lambda: NOW)

    def test_counts_and_estimates(self):
        write(self.root, extra="not json\n{\"model\": 1}\n")
        r = self.build()
        self.assertEqual(len(r["slices"]), 1)
        by = {m["model"]: m for m in r["slices"][0]["by_model"]}
        g = by[GPT]
        self.assertEqual((g["calls"], g["ok"], g["client"], g["server"]), (4, 3, 1, 0))
        self.assertEqual((g["bytes_in"], g["bytes_out"], g["tokens_in_est"], g["tokens_out_est"]), (12_400, 6000, 3100, 1500))
        self.assertEqual(by[QWEN]["server"], 1)
        self.assertEqual(r["slices"][0]["runs"], 3)  # counted, never printed
        self.assertFalse(by[ODD]["priced"])

    def test_uu_agrees_with_the_stop_code_and_unknown_is_worst_case(self):
        write(self.root)
        r = self.build()
        want = bedrockgate.proxy_uu(proxylaunch.usage_by_model(self.root / "usage.jsonl"), {})
        self.assertEqual(r["total_proxy_uu"], want)
        odd = [m for m in r["total"] if m["model"] == ODD][0]
        # 10,000 tokens in and 1,000 out at 2,500,000 micros per 1M = 27,500 micros = 3 UU rounded up; US$0.0275 at list
        self.assertEqual(odd["uu"], 3)
        self.assertAlmostEqual(odd["usd_list"], 0.0275)
        gpt = [m for m in r["total"] if m["model"] == GPT][0]
        self.assertAlmostEqual(gpt["usd_list"], (3100 * 0.15 + 1500 * 0.60) / 1_000_000 * 1.0, places=6)

    def test_two_slices_and_total(self):
        write(self.root, name="usage.jsonl")
        sub = self.tmp / "umwayi-proxy-abc"
        sub.mkdir()
        write(sub, rows=ROWS[:1])
        r = self.build()
        self.assertEqual(len(r["slices"]), 2)
        self.assertEqual(sum(m["calls"] for m in r["total"]), len(ROWS) + 1)

    def test_no_file_is_said_plainly(self):
        text = "\n".join(bedrockreport.render(self.build()))
        self.assertIn("Usage files found: 0", text)
        self.assertIn("no bedrock reading", text)

    def test_output_never_prints_a_run_word(self):
        write(self.root)
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(bedrockreport.main([str(self.root), "--tmp", str(self.tmp)]), 0)
        text = out.getvalue()
        self.assertNotIn("RUNTOKENLIKEWORD", text)
        self.assertIn("1 UU = 10000 micros = US$0.01", text)
        self.assertIn("ESTIMATED", text)
        js = io.StringIO()
        with redirect_stdout(js):
            bedrockreport.main([str(self.root), "--json", "--tmp", str(self.tmp)])
        self.assertNotIn("RUNTOKENLIKEWORD", js.getvalue())
        self.assertEqual(json.loads(js.getvalue())["uu_in_micros"], units.MICROS_PER_UU)

    def test_ledger_side_matches_the_gate(self):
        res = lambda run, m, plat="bedrock": SimpleNamespace(date="2026-12-23", platform=plat, agent="a", micros=m, provider="", model="")  # noqa: E731
        led = SimpleNamespace(reserves={"r1": res("r1", 1_000_000), "r2": res("r2", 500_000), "r3": res("r3", 900_000, "claude")},
                              settles={"r1": SimpleNamespace(micros=800_000, models=(GPT,), tokens=(1000, 200, 0, 0))})
        reading = SimpleNamespace(total_uu=12000, left_uu=12000, read="2026-12-23")
        with mock.patch("umwayi.credits.read", return_value={"bedrock": reading}), mock.patch("umwayi.budget.read_ledger", return_value=led), \
                mock.patch("umwayi.budget.harness_names", return_value=frozenset()):
            lg = bedrockreport.ledger_side(self.root, "2026-12-24")
        self.assertEqual(lg["ledger_uu"], 130)  # 800,000 settled + 500,000 reserved, claude row not counted
        self.assertEqual((lg["left_uu"], lg["stop_at_uu"], lg["status_left_uu"]), (11870, 600, 11870))
        self.assertEqual(lg["by_model"][GPT]["tokens_in"], 1000)
        self.assertEqual(lg["by_model"]["none"]["runs"], 1)
        text = "\n".join(bedrockreport.render({"day": "d", "uu_in_micros": 10000, "units_models": [], "slices": [], "total": [], "total_proxy_uu": 0, "total_usd_list": 0, "ledger": lg}))
        self.assertIn("US$120.00", text)
        self.assertIn("stop line is 600 UU", text)

    def test_bad_root(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(bedrockreport.main([str(self.root / "nope")]), 2)


if __name__ == "__main__":
    unittest.main()
