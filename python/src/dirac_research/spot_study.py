"""10B.1. One unhedged spot leg per high-premium single-symbol signal."""
import argparse
import csv
from collections import Counter, defaultdict
from decimal import Decimal as D, localcontext
from pathlib import Path

from . import fingerprints as fp, regimes as r, walk_forward as w
from .funding_panel import require
from .history import read_candles, sha256, month_bounds
from .history_panel import save
from .spot_paths import BASE, LOTS, RULES, bounds, normalize, policy, scenarios
from .universe import pinned

PIN = "e9661060ab7599a48ac071bdb4d3bdf6d626eeab068c10f865ba7f0afb566990"
KEY = "series fold lag z hold side signal_ms entry_ms early".split()


def inputs(panel, closeout):
    src = pinned(closeout/"report.json", PIN)
    require(src["schema"] == "dirac-closeout-v1" and src["execution_authorized"] is False,
            "wrong closeout")
    header = w.EVENTS.split()[:10]+["matched"]+[f"{k}_{h}h" for h in w.HOLDS for k in ("status", "net1")]
    rows = r.read_csv(closeout/"events.csv", src["files"]["events.csv"], " ".join(header))
    require(len(rows) == src["events"] > 0, "unexpected event count")
    root = panel/"windows"/f"{w.START}_{w.END}"
    doc = pinned(root/"report.json", src["window_sha256"])
    require(doc["interval"] == "1h" and sorted(doc["assets"]) == w.SYMS, "wrong window")
    books = {}
    for s in w.SYMS:
        path = root/(s[:-4].lower()+"-prices")/"spot.csv"
        candles = list(read_candles(path, "spot", "1h"))
        require(sha256(path) == doc["assets"][s]["inputs_sha256"]["spot.csv"]
                and len(candles) == 24144 and all(
                    c.symbol == s and c.open_time_ms == w.FIRST+(i-1)*w.HOUR
                    for i, c in enumerate(candles)), "spot audit "+s)
        books[s] = {c.open_time_ms: c for c in candles}
    return rows, books


def cohort(rows):
    result, seen, counts = [], set(), Counter()
    picks, folds = {}, w.folds()
    for row in rows:
        symbol, lag, fold = row["series"], int(row["lag"]), int(row["fold"])
        if "-" in symbol:
            require(tuple(symbol.split("-")) in w.PAIRS, "bad pair")
            counts["pairs"] += 1
            continue
        require(symbol in w.SYMS and lag in w.LAGS and 1 <= fold <= len(folds), "bad identity")
        _, split, end = folds[fold-1]
        require(int(row["z"]) in w.ZS and int(row["hold"]) in w.HOLDS, "unknown selection")
        choice = picks.setdefault((symbol, lag, fold), row)
        signal, _, _ = r.timing(row, choice, month_bounds(split)[0], month_bounds(end)[0])
        key = symbol, lag, signal
        require(key not in seen, "duplicate entry")
        seen.add(key)
        if row["side"] == "low":
            counts["short_spot"] += 1
            continue
        counts["long_spot"] += 1
        result.append(row)
    require(result and sum(counts.values()) == len(rows), "empty or incomplete cohort")
    return result, counts


def designs():
    result = {}
    for s in w.SYMS:
        for lag in w.LAGS:
            for name, args in RULES.items():
                spec = dict(schema=fp.SCHEMA, method="spot-ohlc-replay-v1",
                    legs=[s+":spot"], dataset_sha256=PIN, start="2023-04-01",
                    split="2024-04-01", end_exclusive="2026-01-01", lookback_hours=24,
                    entry=dict(source="09F-single-high-all", lag_hours=lag, lots=LOTS,
                               normalized_ticks=BASE, keep_early=True),
                    exit=dict(policy=policy(args).spec(), target_cap_per_bar=args[-1]),
                    costs_bps=dict(fee=1, slip_base=1, slip_low=0, slip_high=4),
                    settings=dict(paths="all-HL-orders", gaps="open", source="spot-trade-proxy",
                                  ticks="round-half-even", protection="instant", hedge=False))
                design = fp.identity("spot-paths", "", fp.encode(spec))["design"]
                result[f"{s}-{lag}-{name}"] = dict(spec=spec, design=design)
    require(len({x["design"] for x in result.values()}) == len(result), "duplicate design")
    return result


def study(panel, closeout, out):
    require(not out.exists(), "output exists")
    rows, books = inputs(panel, closeout)
    selected, counts = cohort(rows)
    print("09F cohort", dict(counts), flush=True)
    specs = designs()
    grouped = defaultdict(list)
    out.mkdir()
    with (out/"paths.csv").open("x", newline="") as pf, (out/"events.csv").open("x", newline="") as ef:
        paths = csv.writer(pf, lineterminator="\n")
        events = csv.writer(ef, lineterminator="\n")
        fields = "gross net1 net2 net5 mfe mae draw gap".split()
        paths.writerow(KEY+["rule", "path", "fills"]+fields)
        metrics = ("low1 high1 low2 high2 low5 high5 high_first low_first ambiguous bars "
                   "gap_possible max_mfe max_mae max_draw d1_lo d1_hi d4_lo d4_hi").split()
        events.writerow(KEY+["entry_open", "rule"]+metrics)
        for row in selected:
            key = [row[k] for k in KEY]
            s, lag, fold = row["series"], int(row["lag"]), int(row["fold"])
            start = int(row["entry_ms"])
            candles = [books[s][start+i*w.HOUR] for i in range(5)]
            bars = normalize(candles)
            scores = {}
            for rule, args in RULES.items():
                trials = scenarios(start, bars, args)
                if rule in ("1h", "4h"):
                    raw = (candles[args[0]].open/candles[0].open-1)*10000
                    require(all(abs(t["gross"]-raw) <= D("0.000050001") for t in trials),
                            "time control differs from actual open return")
                for trial in trials:
                    paths.writerow([*key, rule, trial["path"], fp.encode(trial["fills"]),
                                    *(trial[k] for k in fields)])
                scores[rule] = bounds(trials)
            for rule, score in scores.items():
                for h in (1, 4):
                    ref = scores[f"{h}h"]
                    require(ref["low2"] == ref["high2"], "path-dependent time control")
                    score[f"d{h}_lo"] = score["low2"]-ref["low2"]
                    score[f"d{h}_hi"] = score["high2"]-ref["low2"]
                events.writerow([*key, candles[0].open, rule, *(score[m] for m in metrics)])
                for scope in (s, "ALL"):
                    for q in (0, fold):
                        grouped[scope, lag, q, rule].append(score)
    totals = []
    print("lag rule n ambiguous low2 high2 delta1_low delta4_low delta4_high")
    for (s, lag, fold, rule), group in sorted(grouped.items()):
        n = len(group)
        values = {m: sum(x[m] for x in group) for m in metrics}
        for m in metrics:
            if m not in ("ambiguous", "bars", "gap_possible"):
                values[m] /= n
        totals.append([s, lag, fold, rule, n, *values.values()])
        if s == "ALL" and not fold:
            print(lag, rule, n, values["ambiguous"],
                  *(f"{values[k]:.4f}" for k in ("low2", "high2", "d1_lo", "d4_lo", "d4_hi")))
    r.write_csv(out/"comparison.csv", ["series", "lag", "fold", "rule", "n", *metrics], totals)
    save(out/"designs.json", specs)
    save(out/"report.json", dict(schema="dirac-spot-paths-v1", closeout_sha256=PIN,
         coverage=counts, selected=len(selected), rules=RULES,
         files={p.name: sha256(p) for p in sorted(out.iterdir())},
         exploratory=True, portfolio_pnl=False, funding_included=False, financing_included=False, hedged=False,
         execution_authorized=False, trade_recommendations=False))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("panel", "closeout", "out"):
        p.add_argument("--"+field, type=Path, required=True)
    a = p.parse_args()
    with localcontext(prec=50):
        study(a.panel, a.closeout, a.out)
