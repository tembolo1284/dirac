"""Verify an offline spot/perpetual history against a requested UTC calendar."""

import argparse
import csv
import json
import sys
from contextlib import ExitStack, closing
from pathlib import Path
from zlib import error as CompressionError
from zipfile import BadZipFile

from .history import (
    INTERVAL_MS, RESEARCH_SYMBOLS, archive_candles, month_bounds, months,
    read_candles, sha256,
)
from .history_download import BASE
from .review_sweep import write_new

MARKETS = {"spot": "spot", "perpetual": "futures/um"}
# Bit 0 records spot, bit 1 records the perpetual.
LABELS = ("neither", "spot_only", "perpetual_only", "paired")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate manifest key: {key}")
        result[key] = value
    return result


def _entries(path, scope, calendar):
    doc = json.loads(path.read_bytes(), object_pairs_hook=_unique)
    required = dict(scope, schema="dirac-binance-klines-v1", quote_asset="USDT")
    if not isinstance(doc, dict) or any(doc.get(k) != v for k, v in required.items()):
        raise ValueError("manifest does not match the requested history")
    entries = doc.get("entries")
    if not isinstance(entries, list) or len(entries) != 2 * len(calendar):
        raise ValueError("expected two archives per month")

    symbol, interval = scope["symbol"], scope["interval"]
    result = {}
    for item in entries:
        if not isinstance(item, dict):
            raise ValueError("invalid archive entry")
        market, month = item.get("market"), item.get("month")
        if not isinstance(market, str) or market not in MARKETS or month not in calendar:
            raise ValueError("unexpected market or month")
        key = market, month
        if key in result:
            raise ValueError(f"duplicate archive: {market} {month}")
        name = f"{symbol}-{interval}-{month}.zip"
        prefix = MARKETS[market]
        expected = {
            "symbol": symbol,
            "interval": interval,
            "path": f"archives/{market}/{name}",
            "url": f"{BASE}/{prefix}/monthly/klines/{symbol}/{interval}/{name}",
        }
        if any(item.get(k) != v for k, v in expected.items()):
            raise ValueError(f"archive identity mismatch: {market} {month}")
        result[key] = item
    return result


def _mark(root, entry, rows, slots, bit, start, step):
    path = root / entry["path"]
    if not path.resolve(strict=True).is_relative_to(root):
        raise ValueError("archive escapes history directory")
    if sha256(path) != entry.get("sha256"):
        raise ValueError(f"archive checksum mismatch: {path.name}")
    with closing(archive_candles(path, entry)) as candles:
        for candle in candles:
            if next(rows, None) != candle:
                raise ValueError(
                    f"{entry['market']} CSV differs from archive at {candle.open_time_ms}"
                )
            slots[(candle.open_time_ms - start) // step] |= bit
    if sha256(path) != entry["sha256"]:
        raise ValueError(f"archive changed during audit: {path.name}")


def audit(root: Path, symbol: str, interval: str, start: str, end: str) -> dict:
    """Check the existing downloader and normalizer outputs without changing them."""
    if symbol not in RESEARCH_SYMBOLS or interval not in INTERVAL_MS:
        raise ValueError("unsupported symbol or interval")
    scope = dict(symbol=symbol, interval=interval, start=start, end=end)
    calendar = months(start, end)
    step = INTERVAL_MS[interval]
    root = root.resolve(strict=True)
    paths = [root / "manifest.json", root / "spot.csv", root / "perpetual.csv"]
    if any(not p.resolve(strict=True).is_relative_to(root) for p in paths):
        raise ValueError("input escapes history directory")
    inputs = {p.name: sha256(p) for p in paths}
    entries = _entries(paths[0], scope, calendar)
    monthly = []
    longest_gap = gap = 0
    first_missing = last_missing = None

    with ExitStack() as stack:
        streams = {
            market: stack.enter_context(closing(read_candles(path, market, interval)))
            for market, path in zip(MARKETS, paths[1:], strict=True)
        }
        for month in calendar:
            begin, stop = month_bounds(month)
            slots = bytearray((stop - begin) // step)
            spot = root / entries["spot", month]["path"]
            perp = root / entries["perpetual", month]["path"]
            if spot.samefile(perp):
                raise ValueError(f"both markets use the same archive: {month}")
            for bit, market in enumerate(MARKETS):
                _mark(root, entries[market, month], streams[market],
                      slots, 1 << bit, begin, step)
            counts = {name: slots.count(i) for i, name in enumerate(LABELS)}
            monthly.append(dict(month=month, expected=len(slots), **counts))
            for i, mask in enumerate(slots):
                if mask == 3:
                    gap = 0
                    continue
                gap += 1
                longest_gap = max(longest_gap, gap)
                last_missing = begin + i * step
                if first_missing is None:
                    first_missing = last_missing

        for market, rows in streams.items():
            if next(rows, None) is not None:
                raise ValueError(f"extra normalized rows for {market}")

    if inputs != {p.name: sha256(p) for p in paths}:
        raise ValueError("input changed during audit")
    totals = {key: sum(row[key] for row in monthly) for key in ("expected", *LABELS)}
    return {
        "schema": "dirac-history-audit-v1",
        **scope,
        "quote_asset": "USDT",
        "inputs_sha256": inputs,
        "status": "incomplete" if longest_gap else "complete",
        "totals": totals,
        "first_unpaired_open_ms": first_missing,
        "last_unpaired_open_ms": last_missing,
        "longest_unpaired_slots": longest_gap,
        "months": monthly,
        "trade_recommendations": False,
        "execution_authorized": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--symbol", choices=RESEARCH_SYMBOLS, required=True)
    parser.add_argument("--interval", choices=INTERVAL_MS, required=True)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        report = audit(args.root, args.symbol, args.interval, args.start, args.end)
        write_new(args.output, json.dumps(report, sort_keys=True, indent=2) + "\n")
    except (OSError, ValueError, KeyError, csv.Error, BadZipFile, CompressionError, RuntimeError) as exc:
        parser.exit(1, f"history audit failed: {exc}\n")
    totals = report["totals"]
    print(f"{args.symbol} {args.interval} {report['status']} "
          f"{totals['paired']}/{totals['expected']} paired. {args.output}")
    return 0 if report["status"] == "complete" else 3


if __name__ == "__main__":
    sys.exit(main())
