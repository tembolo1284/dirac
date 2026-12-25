"""Offline fixed-horizon price changes after a delayed convergence signal."""
import argparse
import csv
import json
from datetime import datetime, timezone
from decimal import Decimal as D, DecimalException, localcontext
from hashlib import sha256
from pathlib import Path
from statistics import median
from zipfile import BadZipFile
from zlib import error as CompressionError

from .convergence import HOUR, study
from .funding_audit import unique
from .history import month_bounds, read_candles, sha256 as file_hash
from .review_sweep import write_new


def point(books, name, side, entry, exit_ms):
    """Divide by total absolute entry spot notional across matched pairs."""
    symbols = name.split("-")
    direction = 1 if side == "high" else -1
    gross = turnover = D(0)
    for symbol in symbols:
        spot, perp = books[symbol]
        s, p = spot[entry], perp[entry]
        x, y = spot[exit_ms], perp[exit_ms]
        gross += direction * ((x - s) + (p - y)) * 10000 / s
        turnover += (s + p + x + y) / s
        direction *= -1
    return dict(gross_bps=gross / len(symbols), turnover=turnover / len(symbols))


def summarize(points):
    if not points:
        return None
    gross = sum(p["gross_bps"] for p in points)
    turnover = sum(p["turnover"] for p in points)
    stress = {}
    for cost in (1, 2, 5, 10):
        after = [p["gross_bps"] - cost * p["turnover"] for p in points]
        stress[str(cost)] = dict(mean_bps=sum(after) / len(after),
                                 median_bps=median(after), positive=sum(x > 0 for x in after))
    return dict(mean_gross_bps=gross / len(points), break_even_bps_per_fill=gross / turnover,
                after_cost=stress)


def measure(books, name, episodes, stop, lag, horizon):
    if type(lag) is not int or lag < 1:
        raise ValueError("lag must be a positive whole hour")
    hours = sorted({h for h in (1, 4, 8, 12, 24, horizon) if h <= horizon})
    rows = []
    for e in episodes:
        entry = e["entry_ms"] + lag * HOUR
        if entry + horizon * HOUR >= stop:
            continue
        moves = {str(h): point(books, name, e["side"], entry, entry + h * HOUR)
                 for h in hours}
        early = e["status"] == "converged" and e["end_ms"] <= entry
        rows.append(dict(signal_ms=e["entry_ms"], entry_ms=entry, side=e["side"],
                         hit_by_entry=early, moves=moves))
    return dict(signals=len(episodes), eligible=len(rows), excluded=len(episodes)-len(rows),
                early_hits=sum(r["hit_by_entry"] for r in rows),
                by_hour={str(h): summarize([r["moves"][str(h)] for r in rows]) for h in hours},
                observations=rows)


def research(root, report, lag=1):
    source = (root / "report.json").read_bytes()
    raw = report.read_bytes()
    a = json.loads(source, object_pairs_hook=unique)
    b = json.loads(raw, object_pairs_hook=unique)
    if (a["schema"] != "dirac-multi-asset-v1" or b["schema"] != "dirac-convergence-v1"
            or a["interval"] != "1h" or a["quote_asset"] != "USDT"
            or not isinstance(a["assets"], dict) or not isinstance(b["z_threshold"], str)):
        raise ValueError("expected Batch 03 and Batch 04 reports")
    markets = {s: root / (s.removesuffix("USDT").lower() + "-prices") for s in a["assets"]}
    horizon = b["horizon_hours"]
    replay = study(markets, a["start"], a["end"], expected=a["assets"], split=b["split_utc"],
                   lookback=b["lookback_hours"], threshold=D(b["z_threshold"]), horizon=horizon)
    if json.dumps(replay, default=str, sort_keys=True) != json.dumps(b, sort_keys=True):
        raise ValueError("Batch 04 does not match replay")
    books = {}
    for symbol, path in markets.items():
        books[symbol] = [{c.open_time_ms: c.open for c in read_candles(path / (m+".csv"), m, "1h")}
                         for m in ("spot", "perpetual")]
        for file, digest in replay["inputs_sha256"][symbol].items():
            if file_hash(path / file) != digest:
                raise ValueError("price input changed")
    end = month_bounds(a["end"])[1]
    split = b["split_utc"]
    cut = end
    if split:
        date = datetime.strptime(split, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        cut = int(date.timestamp()) * 1000
    result = {}
    with localcontext(prec=50):
        for name, phases in replay["series"].items():
            result[name] = {phase: measure(books, name, row["episodes"],
                                           cut if phase == "train" else end, lag, horizon)
                            for phase, row in phases.items()}
    return dict(schema="dirac-markouts-v1", batch03_sha256=sha256(source).hexdigest(),
                batch04_sha256=sha256(raw).hexdigest(), start=a["start"], end=a["end"],
                split_utc=split, lookback_hours=b["lookback_hours"], z_threshold=b["z_threshold"],
                horizon_hours=horizon, lag_hours=lag, quote_asset="USDT", series=result,
                funding_included=False, financing_included=False, portfolio_pnl=False,
                execution_authorized=False, trade_recommendations=False)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--batch03", required=True, type=Path)
    p.add_argument("--report", required=True, type=Path)
    p.add_argument("--lag", type=int, default=1)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args(argv)
    try:
        doc = research(args.batch03, args.report, args.lag)
        write_new(args.output, json.dumps(doc, default=str, sort_keys=True, indent=2) + "\n")
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, DecimalException,
            csv.Error, BadZipFile, CompressionError, OverflowError) as exc:
        p.exit(1, f"markouts failed: {exc}\n")
    print(f"z={doc['z_threshold']}  lag={args.lag}h  price only, bps")
    print("series           phase      used/all  early  hold    gross     @1bp     @5bp   BE/fill")
    for name, phases in doc["series"].items():
        for phase, row in phases.items():
            count = f"{row['eligible']}/{row['signals']}"
            label = f"{name:16} {phase:9} {count:>8} {row['early_hits']:6}"
            if not row["eligible"]:
                print(label, "  n/a")
                continue
            for h, r in row["by_hour"].items():
                costs = r["after_cost"]
                print(f"{label} {h:>5}h {r['mean_gross_bps']:8.3f} {costs['1']['mean_bps']:8.3f}"
                      f" {costs['5']['mean_bps']:8.3f} {r['break_even_bps_per_fill']:9.3f}")
    print(args.output)


if __name__ == "__main__":
    main()
