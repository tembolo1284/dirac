"""Offline comparison of hourly USDT premiums and optional funding history."""

import argparse
import csv
import json
from decimal import Decimal, DecimalException, localcontext
from itertools import combinations
from pathlib import Path
from zipfile import BadZipFile

from .funding import read_funding
from .funding_audit import audit as audit_funding
from .history import RESEARCH_SYMBOLS, read_candles, sha256
from .history_audit import audit as audit_prices
from .review_sweep import write_new


def stats(values):
    """Basis points, population dispersion, and AR(1) with an intercept."""
    n = len(values)
    if not n:
        raise ValueError("empty series")
    ordered = sorted(values)
    base = ordered[n // 2]
    rel = [v - base for v in values]
    avg = sum(rel) / n
    mean = base + avg
    variance = sum((v - avg) ** 2 for v in rel) / n
    phi = half = None
    if n >= 3:
        # Scale both centered vectors by n-1 to avoid rounding two means.
        m = n - 1
        sx, sy = sum(rel[:-1]), sum(rel[1:])
        xx = xy = Decimal(0)
        for a, b in zip(rel, rel[1:]):
            dx = m * a - sx
            xx += dx * dx
            xy += dx * (m * b - sy)
        if xx:
            phi = xy / xx
            if 0 < phi < 1:
                half = Decimal("0.5").ln() / phi.ln()
    return dict(
        count=n, mean_bps=mean, std_bps=variance.sqrt(),
        p05_bps=ordered[(5 * n - 1) // 100],
        median_bps=(ordered[(n - 1) // 2] + ordered[n // 2]) / 2,
        p95_bps=ordered[(95 * n - 1) // 100],
        positive_count=sum(v > 0 for v in values),
        ar1=phi, half_life_steps=half,
    )


def premiums(root, symbol, start, end):
    check = audit_prices(root, symbol, "1h", start, end)
    if check["status"] != "complete":
        raise ValueError(f"{symbol} incomplete hourly calendar: {check['totals']}")
    spot = read_candles(root / "spot.csv", "spot", "1h")
    perp = read_candles(root / "perpetual.csv", "perpetual", "1h")
    values = []
    for s, p in zip(spot, perp, strict=True):
        if s.open_time_ms != p.open_time_ms or s.symbol != symbol or p.symbol != symbol:
            raise ValueError("unaligned candles")
        values.append((p.close / s.close - 1) * 10000)
    for name, digest in check["inputs_sha256"].items():
        if sha256(root / name) != digest:
            raise ValueError(f"{symbol} input changed during comparison")
    return values, check


def funding(spec, symbol, start, end):
    if spec is None:
        return {"status": "not_requested"}
    root, hours = spec
    if hours <= 0 or 24 % hours:
        raise ValueError("funding hours must divide 24")
    try:
        (root / "funding-manifest.json").stat()
    except FileNotFoundError:
        return {"status": "missing_manifest", "interval_hours": hours}
    response = root / "funding-api.json"
    result = audit_funding(root, symbol, start, end, hours,
                           response if response.is_file() else None)
    if result["schedule_complete"]:
        path = root / "funding.csv"
        rates = [e.funding_rate * 10000 for e in read_funding(path)]
        if sha256(path) != result["inputs_sha256"]["funding"]:
            raise ValueError("funding changed during comparison")
        result["rates_per_event"] = stats(rates)
    return result


def compare(prices, funds, start, end):
    if not prices or set(prices) - set(RESEARCH_SYMBOLS) or set(funds) - set(prices):
        raise ValueError("invalid symbol selection")
    assets, series, spreads = {}, {}, {}
    with localcontext() as ctx:
        ctx.prec = 50
        for symbol in sorted(prices):
            values, check = premiums(prices[symbol], symbol, start, end)
            series[symbol] = values
            assets[symbol] = dict(
                premium=stats(values), months=check["months"],
                inputs_sha256=check["inputs_sha256"],
                funding=funding(funds.get(symbol), symbol, start, end),
            )
        for a, b in combinations(series, 2):
            delta = [x - y for x, y in zip(series[a], series[b], strict=True)]
            spreads[f"{a}-{b}"] = stats(delta)
    return dict(
        schema="dirac-multi-asset-v1", start=start, end=end, interval="1h",
        quote_asset="USDT", assets=assets, premium_differences=spreads,
        execution_authorized=False, trade_recommendations=False,
    )


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--market", nargs=2, action="append", required=True,
                   metavar=("SYMBOL", "PRICE_DIR"))
    p.add_argument("--funding", nargs=3, action="append", default=[],
                   metavar=("SYMBOL", "FUNDING_DIR", "HOURS"))
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args(argv)
    try:
        prices = {s: Path(d) for s, d in a.market}
        funds = {s: (Path(d), int(h)) for s, d, h in a.funding}
        if len(prices) != len(a.market) or len(funds) != len(a.funding):
            raise ValueError("duplicate symbol argument")
        doc = compare(prices, funds, a.start, a.end)
        write_new(a.output, json.dumps(doc, default=str, indent=2, sort_keys=True) + "\n")
    except (OSError, ValueError, TypeError, KeyError, csv.Error, BadZipFile,
            DecimalException, RuntimeError) as exc:
        p.exit(1, f"comparison failed: {exc}\n")
    for name, row in doc["assets"].items():
        v = row["premium"]
        print(f"{name}  hours={v['count']}  mean={v['mean_bps']:.4f} bps  "
              f"funding={row['funding']['status']}")
    print(a.output)


if __name__ == "__main__":
    main()
