"""Offline first passage to a frozen, prior-window premium mean."""

import argparse
import csv
import json
from datetime import datetime, timezone
from decimal import Decimal as D, DecimalException, localcontext
from itertools import combinations
from pathlib import Path
from statistics import median
from zipfile import BadZipFile
from zlib import error as CompressionError

from .funding_audit import unique
from .history import INTERVAL_MS, RESEARCH_SYMBOLS, month_bounds
from .multi_asset import premiums, stats
from .review_sweep import write_new

HOUR = INTERVAL_MS["1h"]


def scan(values, first_ms, lookback=24, threshold=D(2), horizon=24, phase="research"):
    """Use consecutive hourly closes. first_ms is the first availability time."""
    return _scan(values, first_ms, lookback, threshold, horizon, phase,
                 lambda i: stats(values[i - lookback:i]))


def _scan(values, first_ms, lookback, threshold, horizon, phase, prior_at):
    threshold = D(threshold)
    if (type(lookback) is not int or not 3 <= lookback < len(values)
            or type(horizon) is not int or horizon < 1
            or not threshold.is_finite() or threshold <= 0):
        raise ValueError("need 3 <= lookback < phase hours and positive horizon and z")

    episodes, halves = [], []
    active = None
    previous = flat = 0
    for i in range(lookback, len(values)):
        x = values[i]
        t = first_ms + i * HOUR
        prior = prior_at(i)
        mu, sd = prior["mean_bps"], prior["std_bps"]
        half = prior["half_life_steps"]
        if half is not None:
            halves.append(half)
        flat += int(not sd)
        z = (x - mu) / sd if sd else None
        side = 0
        if z is not None and abs(z) >= threshold:
            side = 1 if z > 0 else -1

        if active is None and side and side != previous:
            active = dict(
                entry_ms=t, entry_bps=x, target_bps=mu, prior_std_bps=sd,
                z=z, side="high" if side > 0 else "low",
                ar1=prior["ar1"], half_life_hours=half,
                mfe_bps=D(0), mae_bps=D(0),
                status="censored_split" if phase == "train" else "censored_end",
                full_window=i + horizon < len(values),
            )
            episodes.append(active)
        previous = side
        if active is None:
            continue

        elapsed = (t - active["entry_ms"]) // HOUR
        sign = 1 if active["side"] == "high" else -1
        move = sign * (active["entry_bps"] - x)
        active.update(end_ms=t, end_bps=x, elapsed_hours=elapsed,
                      mfe_bps=max(active["mfe_bps"], move),
                      mae_bps=max(active["mae_bps"], -move))
        crossed = sign * (x - active["target_bps"]) <= 0
        if crossed or elapsed == horizon:
            active["status"] = "converged" if crossed else "timed_out"
            active = None

    eligible = [e for e in episodes if e["full_window"]]
    hits = [D(e["elapsed_hours"]) for e in eligible if e["status"] == "converged"]
    checkpoints = sorted({h for h in (1, 4, 8, 12, 24, 48, horizon) if h <= horizon})
    halves.sort()
    return dict(
        hours=len(values), windows=len(values) - lookback, flat_windows=flat,
        half_life_hours=dict(
            valid=len(halves), unavailable=len(values) - lookback - len(halves),
            p10=halves[(len(halves) - 1) // 10] if halves else None,
            median=median(halves) if halves else None,
            p90=halves[(9 * len(halves) - 1) // 10] if halves else None,
        ),
        total=len(episodes),
        converged=sum(e["status"] == "converged" for e in episodes),
        timed_out=sum(e["status"] == "timed_out" for e in episodes),
        censored=sum(e["status"].startswith("censored") for e in episodes),
        full_horizon=dict(
            eligible=len(eligible),
            hits_by_hour={str(h): sum(t <= h for t in hits) for h in checkpoints},
            median_hit_hours=median(hits) if hits else None,
        ),
        episodes=episodes,
    )


def study(markets, start, end, *, split=None, lookback=24, threshold=D(2),
          horizon=24, expected=None):
    if not markets or set(markets) - set(RESEARCH_SYMBOLS):
        raise ValueError("unsupported market selection")
    first = month_bounds(start)[0] + HOUR
    n = (month_bounds(end)[1] - first) // HOUR + 1
    phases = {"research": (0, n)}
    if split is not None:
        dt = datetime.strptime(split, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        cut = (int(dt.timestamp()) * 1000 - first) // HOUR
        phases = {"train": (0, cut), "test": (cut, n)}
    if any(b - a <= lookback for a, b in phases.values()):
        raise ValueError("each phase needs more hours than the lookback")

    series, hashes, results = {}, {}, {}
    with localcontext(prec=50):
        for name in sorted(markets):
            xs, audit = premiums(markets[name], name, start, end)
            hashes[name] = audit["inputs_sha256"]
            if len(xs) != n:
                raise ValueError("unexpected hourly coverage")
            if expected is not None and hashes[name] != expected[name]["inputs_sha256"]:
                raise ValueError(f"{name} prices differ from Batch 03")
            series[name] = xs

        for a, b in combinations(sorted(markets), 2):
            series[f"{a}-{b}"] = [x - y for x, y in zip(series[a], series[b], strict=True)]
        for name, xs in series.items():
            results[name] = {
                phase: scan(xs[a:b], first + a * HOUR, lookback, threshold, horizon, phase)
                for phase, (a, b) in phases.items()
            }

    return dict(
        schema="dirac-convergence-v1", interval="1h", quote_asset="USDT",
        start=start, end=end, split_utc=split, lookback_hours=lookback,
        z_threshold=threshold, horizon_hours=horizon, inputs_sha256=hashes,
        series=results, funding_included=False, execution_authorized=False,
        trade_recommendations=False,
    )


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch03", type=Path, help="directory containing report.json and price folders")
    group.add_argument("--market", nargs=2, action="append", metavar=("SYMBOL", "DIR"))
    p.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--split", help="first test availability date, YYYY-MM-DD UTC")
    p.add_argument("--lookback", type=int, default=24)
    p.add_argument("--z-threshold", default="2")
    p.add_argument("--horizon", type=int, default=24)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args(argv)
    try:
        expected = None
        if a.batch03:
            if a.start or a.end:
                raise ValueError("--batch03 takes its dates from report.json")
            doc = json.loads((a.batch03 / "report.json").read_bytes(), object_pairs_hook=unique)
            if (not isinstance(doc, dict) or doc["schema"] != "dirac-multi-asset-v1"
                    or doc["interval"] != "1h" or doc["quote_asset"] != "USDT"
                    or not isinstance(doc["assets"], dict)):
                raise ValueError("invalid Batch 03 report")
            expected = doc["assets"]
            a.start, a.end = doc["start"], doc["end"]
            markets = {s: a.batch03 / (s.removesuffix("USDT").lower() + "-prices")
                       for s in expected}
        else:
            markets = {s: Path(d) for s, d in a.market}
            if len(markets) != len(a.market) or not a.start or not a.end:
                raise ValueError("supply distinct markets with --start and --end")

        result = study(markets, a.start, a.end, split=a.split, lookback=a.lookback,
                       threshold=D(a.z_threshold), horizon=a.horizon, expected=expected)
        write_new(a.output, json.dumps(result, indent=2, default=str, sort_keys=True) + "\n")
    except (OSError, ValueError, TypeError, KeyError, DecimalException, RuntimeError,
            csv.Error, BadZipFile, CompressionError, OverflowError) as exc:
        p.exit(1, f"convergence failed: {exc}\n")

    for name, parts in result["series"].items():
        for phase, row in parts.items():
            full = row["full_horizon"]
            hits = full["hits_by_hour"][str(a.horizon)]
            cohort = f"{hits}/{full['eligible']}" if full["eligible"] else "n/a"
            print(f"{name:16} {phase:8} episodes={row['total']} "
                  f"converged={row['converged']} timed_out={row['timed_out']} "
                  f"censored={row['censored']} full_window={cohort}")
    print(a.output)


if __name__ == "__main__":
    main()
