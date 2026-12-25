"""G-0623 (Q-1297): the ledger by model table of `deploy/bedrockreport.py` shows UU, US$, tokens in and out and the tokens at list US$, with a total
row, and splits a settled run of several models by the proxy usage rows of that run. Fakes only, no network."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import bedrockreport
from umwayi import units

GPT, QWEN = "openai.gpt-oss-120b-1:0", "qwen.qwen3-coder-next"


def res(m, date="2026-12-24"):
    return SimpleNamespace(date=date, platform="bedrock", agent="a", micros=m, provider="", model="")


def ledger(reserves, settles):
    return SimpleNamespace(reserves=reserves, settles=settles)


def side(led, by_run=None):
    reading = SimpleNamespace(total_uu=12000, left_uu=12000, read="2026-12-23")
    with mock.patch("umwayi.credits.read", return_value={"bedrock": reading}), mock.patch("umwayi.budget.read_ledger", return_value=led), \
            mock.patch("umwayi.budget.harness_names", return_value=frozenset()):
        return bedrockreport.ledger_side("root", "2026-12-24", by_run)


def text(lg):
    return "\n".join(bedrockreport.render({"day": "d", "uu_in_micros": units.MICROS_PER_UU, "units_models": [], "slices": [], "total": [],
                                           "total_proxy_uu": 0, "total_usd_list": 0, "ledger": lg}))


class TokensByModel(unittest.TestCase):
    def test_single_model_row_has_tokens_uu_and_list_price(self):
        led = ledger({"r1": res(900_000)}, {"r1": SimpleNamespace(micros=800_000, models=(GPT,), tokens=(1_000_000, 200_000, 0, 0))})
        row = side(led)["by_model"][GPT]
        self.assertEqual((row["tokens_in"], row["tokens_out"], row["micros"]), (1_000_000, 200_000, 800_000))
        self.assertGreater(row["list_micros"], 0)
        out = text(side(led))
        self.assertIn("tok_in", out)
        self.assertIn("tokens at list US$", out)

    def test_total_row_adds_every_model_row(self):
        led = ledger({"r1": res(900_000), "r2": res(500_000)},
                     {"r1": SimpleNamespace(micros=800_000, models=(GPT,), tokens=(1000, 200, 0, 0)),
                      "r2": SimpleNamespace(micros=300_000, models=(QWEN,), tokens=(500, 50, 0, 0))})
        lines = text(side(led)).splitlines()
        total = [ln for ln in lines if ln.strip().startswith("TOTAL")]
        self.assertEqual(len(total), 1)
        cells = total[0].split()
        self.assertEqual(cells[1:5], ["2", "2", "1500", "250"])
        self.assertEqual(cells[5], "110")  # 1,100,000 micros = 110 UU

    def test_multi_model_run_is_split_by_proxy_rows(self):
        led = ledger({"run-1": res(1_000_000)}, {"run-1": SimpleNamespace(micros=1_000_000, models=(GPT, QWEN), tokens=(9999, 9999, 0, 0))})
        by_run = {"run-1": {GPT: [4000, 400], QWEN: [12000, 1200]}}
        lg = side(led, by_run)
        self.assertEqual(sorted(lg["by_model"]), sorted([GPT, QWEN]))
        self.assertEqual(sum(r["micros"] for r in lg["by_model"].values()), 1_000_000)  # the money is split exactly, never added
        self.assertEqual(lg["by_model"][GPT]["tokens_in"], 1000)
        self.assertEqual(lg["by_model"][QWEN]["tokens_in"], 3000)
        self.assertGreater(lg["by_model"][QWEN]["micros"], lg["by_model"][GPT]["micros"])
        self.assertIn("split by proxy rows", text(lg))

    def test_multi_model_run_without_proxy_rows_says_so(self):
        led = ledger({"run-1": res(1_000_000)}, {"run-1": SimpleNamespace(micros=1_000_000, models=(GPT, QWEN), tokens=(9999, 9999, 0, 0))})
        lg = side(led, {"other-run": {GPT: [4000, 400]}})
        key = f"{GPT}, {QWEN}"
        self.assertEqual(lg["by_model"][key]["tokens_in"], 9999)
        self.assertIn("tokens not split: more than one model, no proxy rows of this run", text(lg))
        self.assertEqual(lg["by_model"][key]["list_micros"], 0)  # not priced as one model: the report does not guess

    def test_run_word_is_cut_like_the_proxy_cuts_it(self):
        self.assertEqual(bedrockreport.run_word("a b/c_d-e" + "x" * 50), ("abc_d-e" + "x" * 50)[:40])

    def test_split_keeps_the_sum(self):
        self.assertEqual(sum(bedrockreport._split(1001, [1, 1, 1])), 1001)
        self.assertEqual(bedrockreport._split(100, [0, 0]), [0, 100])

    def test_read_rows_groups_by_run_word(self):
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "usage.jsonl"
            rows = [{"t": 1, "model": GPT, "status": 200, "bytes_in": 40, "bytes_out": 8, "run": "r1"},
                    {"t": 2, "model": QWEN, "status": 200, "bytes_in": 80, "bytes_out": 4, "run": "r1"},
                    {"t": 3, "model": GPT, "status": 200, "bytes_in": 4, "bytes_out": 4, "run": "r1"}]
            p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
            got = bedrockreport.read_rows(p)["by_run"]
        self.assertEqual(got, {"r1": {GPT: [44, 12], QWEN: [80, 4]}})


if __name__ == "__main__":
    unittest.main()
