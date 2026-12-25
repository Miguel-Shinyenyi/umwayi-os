"""G-0590: a read only report of what the Bedrock credential proxy measured, next to the ledger.

    python3 -m deploy.bedrockreport ROOT [--json] [--tmp DIR]

It finds every proxy usage file (one file is one slice) under ROOT and in the temp folder (`umwayi-proxy-*/usage.jsonl`, where `proxylaunch.running`
makes it), reads each with `proxylaunch.usage_by_model` and the same row reader, and prints per slice and in total, per model: calls, status
counts, bytes in and out, tokens, UU and US dollars. Then the ledger side: the Bedrock UU the credit gate counts (`bedrockgate.spent_uu_since`,
the call `container.stop_verdict` uses), what is left of the credits and the 5 percent stop line. It changes nothing and calls nothing.

Tokens: the usage file holds bytes, not tokens (the proxy never opens a body). Every token number here is ESTIMATED as bytes // 4
(`bedrockgate.BYTES_PER_TOKEN`), high on purpose. UU is what `bedrockgate.proxy_uu` gives: the units.yaml rate of the model, or the worst case for a
model with no rate. The dollar column is at the list price of `deploy/bedrock_bench.PRICES` (unknown model: the same worst case), for a check
against the AWS bill. 1 UU = units.MICROS_PER_UU = 10,000 micros = US$0.01. Run words are only counted, never printed (a word is a label the harness
chose and may look like a token). The files hold no body, no key, no token."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time

from deploy import bedrock_bench, proxylaunch
from umwayi import bedrockgate, budget, credits, units

SKIP_DIRS = (".git", "node_modules", "__pycache__")
MICROS_PER_USD = 1_000_000


def find_files(root, tmp=None) -> list:
    """The usage files under `root` (any `usage*.jsonl`) and `tmp`/umwayi-proxy-*/usage.jsonl, oldest first by change time, no repeats."""
    paths = []
    for folder, dirs, files in os.walk(os.fspath(root)):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        paths += [os.path.join(folder, n) for n in files if n.startswith("usage") and n.endswith(".jsonl")]
    base = tmp or tempfile.gettempdir()
    try:
        paths += [os.path.join(base, d, "usage.jsonl") for d in os.listdir(base) if d.startswith("umwayi-proxy-")]
    except OSError:
        pass
    found = {}
    for path in paths:
        try:
            found[os.path.realpath(path)] = os.stat(path).st_mtime
        except OSError:
            continue
    return [p for p, _ in sorted(found.items(), key=lambda kv: (kv[1], kv[0]))]


def read_rows(path) -> dict:
    """`{model: {calls, ok, client, server, other, bytes_in, bytes_out}}`, `runs` (a count of distinct run words), first and last time of one file.
    A missing file or a bad row adds nothing."""
    models, runs, times, by_run = {}, set(), [], {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            for text in f:
                try:
                    row = json.loads(text)
                    model, status = str(row["model"]), int(row.get("status", 0))
                    n_in, n_out = int(row["bytes_in"]), int(row["bytes_out"])
                except (ValueError, KeyError, TypeError):
                    continue
                m = models.setdefault(model, {"calls": 0, "ok": 0, "client": 0, "server": 0, "other": 0, "bytes_in": 0, "bytes_out": 0})
                m["calls"] += 1
                m["bytes_in"] += n_in
                m["bytes_out"] += n_out
                m["ok" if status == 200 else "client" if 400 <= status < 500 else "server" if 500 <= status < 600 else "other"] += 1
                runs.add(str(row.get("run", "")))
                r = by_run.setdefault(str(row.get("run", "")), {}).setdefault(model, [0, 0])
                r[0] += n_in
                r[1] += n_out
                if isinstance(row.get("t"), int):
                    times.append(row["t"])
    except OSError:
        pass
    return {"models": models, "by_run": by_run, "runs": len(runs), "first": min(times) if times else None, "last": max(times) if times else None}


def prices(model, rates=None):
    """`(input, output)` micros per 1M tokens at the LIST price (bedrock_bench.PRICES), the worst case when the model is not listed."""
    got = bedrock_bench.PRICES.get(model)
    if got is not None:
        return int(round(got[0] * MICROS_PER_USD)), int(round(got[1] * MICROS_PER_USD))
    return bedrockgate.WORST_MICROS_PER_MTOK, bedrockgate.WORST_MICROS_PER_MTOK


def list_micros(model, n_in_bytes, n_out_bytes) -> int:
    p_in, p_out = prices(model)
    scaled = (n_in_bytes // bedrockgate.BYTES_PER_TOKEN) * p_in + (n_out_bytes // bedrockgate.BYTES_PER_TOKEN) * p_out
    return -(-scaled // 1_000_000)


def per_model(models, unit_models) -> list:
    out = []
    for name in sorted(models):
        m = models[name]
        out.append({"model": name, **m, "tokens_in_est": m["bytes_in"] // bedrockgate.BYTES_PER_TOKEN, "tokens_out_est": m["bytes_out"] // bedrockgate.BYTES_PER_TOKEN,
                    "uu": bedrockgate.proxy_uu({name: (m["calls"], m["bytes_in"], m["bytes_out"])}, unit_models),
                    "usd_list": list_micros(name, m["bytes_in"], m["bytes_out"]) / MICROS_PER_USD, "priced": name in bedrock_bench.PRICES})
    return out


def merge(slices) -> dict:
    total = {}
    for s in slices:
        for name, m in s["models"].items():
            t = total.setdefault(name, {k: 0 for k in m})
            for k, v in m.items():
                t[k] += v
    return total


def run_word(run) -> str:
    """The word the proxy files a run under: the run id cut like `proxylaunch.run_token` does it."""
    return "".join(c for c in str(run or "") if c.isalnum() or c in "_-")[:40]


def _split(micros, parts) -> list:
    """`micros` split in proportion to `parts` (weights), the last one takes the remainder, so the sum stays exact."""
    total, out, left = sum(parts), [], micros
    for i, w in enumerate(parts):
        got = left if i == len(parts) - 1 else (micros * w // total if total else 0)
        out.append(got)
        left -= got
    return out


def _row(by_model, key, note=""):
    return by_model.setdefault(key, {"runs": 0, "settled": 0, "micros": 0, "tokens_in": 0, "tokens_out": 0, "list_micros": 0, "note": note})


def ledger_side(root, today, by_run=None) -> dict:
    """The Bedrock UU of the ledger and the credits, by the code the stop verdict uses. Never raises: the reason goes in `error`.
    `by_run` is `{run word: {model: [bytes in, bytes out]}}` of the proxy files. A settled run with more than one model is split over its models by
    those rows (tokens are bytes // 4, the money in proportion to the bytes); with no proxy row of that run the row keeps the model list and says so."""
    try:
        reading = credits.read(root).get(bedrockgate.PLATFORM)
        ledger = budget.read_ledger(root)
        names = budget.harness_names(root)
    except Exception as e:  # noqa: BLE001  a report that cannot read one file still prints the rest
        return {"error": f"{type(e).__name__}"}
    if reading is None or reading.total_uu is None:
        return {"error": "no bedrock reading in credits.yaml"}
    spent = bedrockgate.spent_uu_since(ledger, reading.read, names)
    got = bedrockgate.status({bedrockgate.PLATFORM: reading}, ledger, today, names)
    left = max(0, reading.left_uu - spent)
    by_model = {}
    for run, r in ledger.reserves.items():
        if r.date < reading.read or not bedrockgate.spent_uu_since(budget.Ledger({run: r}, {k: v for k, v in ledger.settles.items() if k == run}), reading.read, names):
            continue
        s = ledger.settles.get(run)
        spent_micros = s.micros if s is not None else r.micros
        proxy = (by_run or {}).get(run_word(run)) if s is not None and len(s.models) > 1 else None
        if proxy:  # more than one model: the proxy rows of this run tell what each model took
            names = sorted(proxy)
            for name, part in zip(names, _split(spent_micros, [sum(proxy[n]) for n in names])):
                row = _row(by_model, name, "split by proxy rows")
                row["runs"] += 1
                row["settled"] += 1
                row["micros"] += part
                row["tokens_in"] += proxy[name][0] // bedrockgate.BYTES_PER_TOKEN
                row["tokens_out"] += proxy[name][1] // bedrockgate.BYTES_PER_TOKEN
                row["list_micros"] += list_micros(name, proxy[name][0], proxy[name][1])
            continue
        key = ", ".join(s.models) if s is not None and s.models else (r.model or "none")
        row = _row(by_model, key, "tokens not split: more than one model, no proxy rows of this run" if s is not None and len(s.models) > 1 else "")
        row["runs"] += 1
        row["micros"] += spent_micros
        if s is not None:
            row["settled"] += 1
            row["tokens_in"] += s.tokens[0]
            row["tokens_out"] += s.tokens[1]
            if len(s.models) == 1:  # Q-1297: the tokens of the run at the list price, for the gap to the ledger UU
                row["list_micros"] += bedrockgate.list_micros({(s.models[0], "input"): s.tokens[0], (s.models[0], "output"): s.tokens[1]}) or 0
    return {"read": reading.read, "total_uu": reading.total_uu, "reading_left_uu": reading.left_uu, "ledger_uu": spent, "left_uu": left,
            "stop_at_uu": reading.total_uu * bedrockgate.STOP_PERCENT // 100, "status_left_uu": got[0] if got else None, "by_model": by_model,
            "total_usd": reading.total_uu * units.MICROS_PER_UU / MICROS_PER_USD}


def build(root, tmp=None, now=time.time) -> dict:
    day = time.strftime("%Y-%m-%d", time.gmtime(now()))
    try:
        unit_models = units.load(root, day).models or {}
    except Exception:  # noqa: BLE001  no usable units.yaml: every model is priced at the worst case, and the report says so
        unit_models = {}
    slices, by_run = [], {}
    for path in find_files(root, tmp):
        rows = read_rows(path)
        for word, models in rows["by_run"].items():
            for name, (b_in, b_out) in models.items():
                got = by_run.setdefault(word, {}).setdefault(name, [0, 0])
                got[0] += b_in
                got[1] += b_out
        slices.append({"file": path, "runs": rows["runs"], "first": rows["first"], "last": rows["last"], "models": rows["models"]})
    total = merge(slices)
    for s in slices:
        s["by_model"] = per_model(s.pop("models"), unit_models)
    all_models = per_model(total, unit_models)
    proxy_uu = bedrockgate.proxy_uu({n: (m["calls"], m["bytes_in"], m["bytes_out"]) for n, m in total.items()}, unit_models)
    return {"day": day, "uu_in_micros": units.MICROS_PER_UU, "units_models": sorted(unit_models), "slices": slices, "total": all_models, "total_proxy_uu": proxy_uu,
            "total_usd_list": sum(m["usd_list"] for m in all_models), "ledger": ledger_side(root, day, by_run)}


def _t(v):
    return "-" if v is None else time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(v)) + "Z"


def _model_lines(rows) -> list:
    out = [f"    {'model':<34} {'calls':>5} {'200':>4} {'4xx':>4} {'5xx':>4} {'bytes_in':>10} {'bytes_out':>10} {'tok_in~':>9} {'tok_out~':>9} {'UU':>6} {'US$ list':>9}"]
    for m in rows:
        out.append(f"    {m['model']:<34} {m['calls']:>5} {m['ok']:>4} {m['client']:>4} {m['server']:>4} {m['bytes_in']:>10} {m['bytes_out']:>10} "
                   f"{m['tokens_in_est']:>9} {m['tokens_out_est']:>9} {m['uu']:>6} {m['usd_list']:>9.4f}" + ("" if m["priced"] else "  (not in price table: worst case)"))
    return out


def render(r) -> list:
    out = ["Bedrock proxy usage report (read only).",
           f"Units: 1 UU = {r['uu_in_micros']} micros = US$0.01. Tokens are ESTIMATED: bytes // {bedrockgate.BYTES_PER_TOKEN} (the files hold bytes, never tokens), so they run high.",
           "UU column: units.yaml rate of the model (what the stop uses), else the worst case; rounded up per model. US$ list: bedrock_bench.PRICES list price, for the AWS bill.",
           f"Models with a units.yaml rate: {', '.join(r['units_models']) or 'none (every model is at the worst case)'}",
           f"Usage files found: {len(r['slices'])}" + ("" if r["slices"] else " (the proxy deletes its file when a slice ends, so only the ledger below remains)")]
    for i, s in enumerate(r["slices"], 1):
        out += [f"== slice {i}: {s['file']}", f"   first call {_t(s['first'])}, last call {_t(s['last'])}, run words (count only): {s['runs']}"] + _model_lines(s["by_model"])
    if r["slices"]:
        out += ["== total of all slices"] + _model_lines(r["total"])
        out.append(f"   proxy UU of all slices (rounded once): {r['total_proxy_uu']}; US$ at list price: {r['total_usd_list']:.4f}")
    lg = r["ledger"]
    out.append("== ledger and credits (bedrockgate.spent_uu_since, the call the stop verdict uses)")
    if "error" in lg:
        out.append(f"   not shown: {lg['error']}")
    else:
        out += [f"   credits: {lg['total_uu']} UU = US${lg['total_usd']:.2f}, read {lg['read']}, left at the reading {lg['reading_left_uu']} UU",
                f"   Bedrock ledger spend since the reading: {lg['ledger_uu']} UU = US${lg['ledger_uu'] / 100:.2f}",
                f"   left now: {lg['left_uu']} UU = US${lg['left_uu'] / 100:.2f}; the 5 percent stop line is {lg['stop_at_uu']} UU = US${lg['stop_at_uu'] / 100:.2f} (stop when left is at or under it)",
                "   ledger by model (settled rows hold the model list and the agent's own token report; an open row is its reservation):",
                f"    {'model(s)':<40} {'runs':>5} {'settled':>8} {'tok_in':>10} {'tok_out':>10} {'UU':>7} {'US$':>8} {'tokens at list US$':>19}"]
        tot = {"runs": 0, "settled": 0, "micros": 0, "tokens_in": 0, "tokens_out": 0, "list_micros": 0}
        for name, b in sorted(lg["by_model"].items()):
            uu = -(-b["micros"] // units.MICROS_PER_UU)
            for k in tot:
                tot[k] += b[k]
            out.append(f"    {name:<40} {b['runs']:>5} {b['settled']:>8} {b['tokens_in']:>10} {b['tokens_out']:>10} {uu:>7} {b['micros'] / MICROS_PER_USD:>8.4f} {b['list_micros'] / MICROS_PER_USD:>19.4f}"
                       + (f"  ({b['note']})" if b.get("note") else ""))
        uu = -(-tot["micros"] // units.MICROS_PER_UU)
        out.append(f"    {'TOTAL':<40} {tot['runs']:>5} {tot['settled']:>8} {tot['tokens_in']:>10} {tot['tokens_out']:>10} {uu:>7} {tot['micros'] / MICROS_PER_USD:>8.4f} {tot['list_micros'] / MICROS_PER_USD:>19.4f}")
        out.append("   tokens are the agent's own report (settled rows) or bytes // 4 (split rows). Tokens at list US$ counts single model and split rows only: compare it with the US$ column and the AWS bill.")
    return out


def main(argv=None, out=print) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m deploy.bedrockreport", description="Read only report of the Bedrock proxy usage files and the ledger.")
    ap.add_argument("root")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--tmp", help="the temp folder to search for umwayi-proxy-* (default: the system temp folder)")
    a = ap.parse_args(argv)
    if not os.path.isdir(a.root):
        out("bedrockreport: ROOT is not a folder")
        return 2
    report = build(a.root, a.tmp)
    for line in ([json.dumps(report, indent=1, sort_keys=True)] if a.json else render(report)):
        out(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
