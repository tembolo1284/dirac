"""Rolling 12-month training and three-month price-only evaluation."""
import argparse
import csv
import io
from concurrent.futures import ProcessPoolExecutor
from decimal import Decimal as D, localcontext
from functools import cache
from itertools import combinations
from pathlib import Path

from .convergence import HOUR, _scan
from .funding_panel import require
from .history import RESEARCH_SYMBOLS, month_bounds, months, read_candles, sha256
from .history_panel import save
from .markouts import measure
from .multi_asset import premiums, stats
from .universe import pinned

START, END = "2023-04", "2025-12"
FIRST = month_bounds(START)[0] + HOUR
SYMS = sorted(RESEARCH_SYMBOLS)
PAIRS = list(combinations(SYMS, 2))
LAGS, ZS, HOLDS = (1, 2), (2, 3), (1, 4, 8, 12, 24)
FEES = (1, 2, 5, 10)
MIN_TRAIN = 30


def folds():
    m = months(START, "2026-01")
    return [(m[i], m[i+12], m[i+15]) for i in range(0, len(m)-15, 3)]


def load(panel, pin):
    doc = pinned(panel / "report.json", pin)
    require(doc["schema"] == "dirac-universe-v1" and sorted(doc["symbols"]) == SYMS
            and doc["fixed_8h_required"] is True and doc["portfolio_pnl"] is False
            and doc["execution_authorized"] is False and doc["trade_recommendations"] is False,
            "unexpected 08G universe")
    matches = [w for w in doc["windows"] if (w["start"], w["end"]) == (START, END)]
    require(len(matches) == 1, "need one complete 33-month joint window")
    digest = matches[0]["sha256"]
    root = panel / "windows" / f"{START}_{END}"
    sub = pinned(root / "report.json", digest)
    require(sub["schema"] == "dirac-multi-asset-v1" and sub["interval"] == "1h"
            and sub["quote_asset"] == "USDT" and (sub["start"], sub["end"]) == (START, END)
            and sorted(sub["assets"]) == SYMS
            and set(sub["premium_differences"]) == {f"{a}-{b}" for a, b in PAIRS},
            "window mismatch")
    prices, books = {}, {}
    for s in SYMS:
        path = root / (s[:-4].lower() + "-prices")
        prices[s], audit = premiums(path, s, START, END)
        refs = sub["assets"][s]["inputs_sha256"]
        require(len(prices[s]) == 24144 and audit["inputs_sha256"] == refs
                and set(refs) == {"manifest.json", "spot.csv", "perpetual.csv"},
                f"{s} price audit mismatch")
        books[s] = [{c.open_time_ms: c.open for c in read_candles(path / (k+".csv"), k, "1h")}
                    for k in ("spot", "perpetual")]
        for file, expected in refs.items():
            require(sha256(path / file) == expected, f"changed {s} {file}")
        print("Verified", s, len(prices[s]), "paired hours")
    for a, b in PAIRS:
        prices[f"{a}-{b}"] = [x-y for x, y in zip(prices[a], prices[b], strict=True)]
    return prices, books, digest


def cohort(episodes, stop):
    return [e for e in episodes if e["entry_ms"] + (max(LAGS)+24)*HOUR < stop]


def grid(xs, prior, books, name, fold, phase, start, end, picks, events):
    lo, stop = month_bounds(start)[0], month_bounds(end)[0]
    a, b = max(0, (lo-FIRST)//HOUR), (stop-FIRST)//HOUR
    require(0 <= a < b <= len(xs), "outside panel")
    segment = xs[a:b]
    sd = stats(segment)["std_bps"]
    rows = {}
    for z in ZS:
        scan = _scan(segment, FIRST+a*HOUR, 24, z, 24, phase, lambda i: prior(a+i))
        kept = cohort(scan["episodes"], stop)
        halves = scan["half_life_hours"]
        for lag in LAGS:
            m = measure(books, name, kept, stop, lag, 24)
            require(m["eligible"] == len(kept), "unequal delay samples")
            for h in HOLDS:
                v = m["by_hour"][str(h)]
                hits = sum(e["status"] == "converged" and e["elapsed_hours"] <= h for e in kept)
                row = dict(series=name, fold=fold, phase=phase, start=start, stop=end,
                           z=z, lag=lag, hold=h, signals=scan["total"], n=len(kept),
                           early=m["early_hits"], hits_from_signal=hits, std_bps=sd,
                           half_life_h=halves["median"], valid_halves=halves["valid"],
                           gross=v and v["mean_gross_bps"], be_fill=v and v["break_even_bps_per_fill"])
                for fee in FEES:
                    row[f"fee{fee}"] = v and v["after_cost"][str(fee)]["mean_bps"]
                key = lag, z, h
                rows[key] = row
                if phase == "test" and picks.get(lag) == key:
                    for obs in m["observations"]:
                        t, point = obs["entry_ms"], obs["moves"][str(h)]
                        events.writerow([name, fold, lag, z, h, obs["side"], obs["signal_ms"],
                                         t, t+h*HOUR, obs["hit_by_entry"],
                                         point["gross_bps"], point["turnover"]])
    return rows


def choose(rows, lag):
    keys = [k for k, r in rows.items() if k[0] == lag and r["n"] >= MIN_TRAIN]
    return max(keys, key=lambda k: (rows[k]["fee1"], -k[2], -k[1]), default=None)


def summary(pairs):
    used = [(a, b) for a, b in pairs if b["n"]]
    n = sum(b["n"] for a, b in used)

    def avg(key, delta=False):
        if n:
            return sum(b["n"]*(b[key] - (a[key] if delta else 0)) for a, b in used) / n

    return dict(selected=len(pairs), scored=len(used), n=n, gross=avg("gross"),
                fee1=avg("fee1"), fee5=avg("fee5"), delta1=avg("fee1", True),
                positive_folds=sum(b["fee1"] > 0 for a, b in used))


def evaluate(name, xs, books, writer, events):
    @cache
    def prior(i):
        return stats(xs[i-24:i])

    records = {lag: [] for lag in LAGS}
    for fold, (start, split, end) in enumerate(folds(), 1):
        args = xs, prior, books, name, fold
        train = grid(*args, "train", start, split, {}, events)
        picks = {lag: choose(train, lag) for lag in LAGS}
        test = grid(*args, "test", split, end, picks, events)
        for rows in (train, test):
            for key, row in rows.items():
                writer.writerow(dict(row, selected=picks[key[0]] == key))
        for lag, key in picks.items():
            if key is not None:
                records[lag].append((train[key], test[key]))
    prior.cache_clear()
    return {str(lag): summary(records[lag]) for lag in LAGS}


FIELDS = ("series fold phase start stop z lag hold signals n early hits_from_signal "
          "std_bps half_life_h valid_halves gross be_fill fee1 fee2 fee5 fee10 selected")
EVENTS = "series fold lag z hold side signal_ms entry_ms exit_ms early gross_bps turnover"


def worker(job):
    name, xs, books = job
    g, e = io.StringIO(), io.StringIO()
    with localcontext(prec=50):
        scores = evaluate(name, xs, books, csv.DictWriter(g, FIELDS.split(), lineterminator="\n"),
                          csv.writer(e, lineterminator="\n"))
    return name, scores, g.getvalue(), e.getvalue()


def run(panel, pin, out):
    out.mkdir()
    with localcontext(prec=50):
        prices, books, digest = load(panel, pin)
        results = {}
        jobs = ((name, xs, {s: books[s] for s in name.split("-")}) for name, xs in prices.items())
        with (out/"grid.csv").open("x", newline="") as g, (out/"events.csv").open("x", newline="") as e:
            g.write(FIELDS.replace(" ", ",") + "\n")
            e.write(EVENTS.replace(" ", ",") + "\n")
            print("series lag selected scored positive n gross fee1 fee5 delta1")
            with ProcessPoolExecutor(max_workers=4) as pool:
                for name, scores, grid_text, events_text in pool.map(worker, jobs):
                    results[name] = scores
                    g.write(grid_text)
                    e.write(events_text)
                    for lag, r in scores.items():
                        print(name, lag, r["selected"], r["scored"], r["positive_folds"], r["n"],
                              *(f"{r[k]:.3f}" if r[k] is not None else "n/a"
                                for k in ("gross", "fee1", "fee5", "delta1")))
        save(out/"report.json", dict(
            schema="dirac-walk-forward-v1", universe_sha256=pin, window_sha256=digest,
            files={f: sha256(out/f) for f in ("grid.csv", "events.csv")},
            folds=folds(), boundaries="UTC month starts, exclusive stop", lookback_h=24,
            horizon_h=24, lags_h=LAGS, thresholds=ZS, holds_h=HOLDS, costs_bps_per_fill=FEES,
            min_train=MIN_TRAIN, selection="max train fee1 per series and lag, shortest hold then lowest z",
            out_of_sample=results, funding_included=False, financing_included=False,
            portfolio_pnl=False, execution_authorized=False, trade_recommendations=False))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--panel", type=Path, required=True)
    p.add_argument("--sha256", required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    run(args.panel, args.sha256, args.out)
