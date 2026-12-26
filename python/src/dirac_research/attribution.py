"""Offline funding and carrying costs for Batch 05 markouts."""
import argparse
import csv
import json
from bisect import bisect_left, bisect_right
from collections import Counter
from decimal import Decimal as D, DecimalException, localcontext
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile
from zlib import error as CompressionError

from .funding import decimal_value, read_funding
from .funding_audit import audit, unique
from .funding_marks import enrich_marks
from .history import read_candles, sha256 as digest
from .markouts import HOUR, research
from .review_sweep import write_new
from .spread_research import funding_result


def load_events(folder, symbol, doc, pin):
    if folder is None:
        return None, {"status": "missing_archive"}
    raw = folder / "funding.csv"
    api = folder / "funding-api.json"
    response = api if api.is_file() else None
    check = audit(folder, symbol, doc["start"], doc["end"], pin.get("interval_hours", 8), response)
    hashes = check["inputs_sha256"]
    for key in ("funding", "response"):
        old = pin.get("inputs_sha256", {}).get(key)
        if old and hashes.get(key) != old:
            raise ValueError(f"{symbol} {key} differs from Batch 03")
    if not check["schedule_complete"]:
        return None, check
    with TemporaryDirectory() as tmp:
        path = raw
        if response:
            path = Path(tmp) / "marked.csv"
            enrich_marks(raw, api, path)
        events = read_funding(path)
    if (digest(raw) != hashes["funding"] or digest(folder / "funding-manifest.json") != hashes["manifest"]
            or (response and digest(api) != hashes["response"])):
        raise ValueError("funding changed during replay")
    return (events, [e.funding_time_ms for e in events]), check


def payment(feed, start, end, spot, sign):
    if feed is None:
        return dict(status="no_verified_schedule", funding_bps=None)
    events, times = feed
    info = funding_result(events, times, start, end, D(1))
    status = info["funding_status"]
    amounts = []
    if status == "complete":
        for e in events[bisect_right(times, start):bisect_left(times, end)]:
            bps = sign * e.short_payment(D(1)) * 10000 / spot
            amounts.append(dict(ms=e.funding_time_ms, rate=e.funding_rate, mark=e.payment_mark,
                                signed_bps=bps))
    total = sum((a["signed_bps"] for a in amounts), D(0)) if status == "complete" else None
    return dict(status=status, events=info["funding_events"], missing_marks=info["missing_marks"],
                payments=amounts, funding_bps=total)


def attribute(name, row, h, books, feeds, costs):
    start = row["entry_ms"]
    end = start + int(h) * HOUR
    move = row["moves"][h]
    symbols = name.split("-")
    sign = 1 if row["side"] == "high" else -1
    fraction = D(h) / 8760
    finance = borrow = D(0)
    legs = {}
    for s in symbols:
        spot = books[s][start]
        if sign == 1:
            finance += costs["finance"] * fraction
        else:
            borrow += costs["borrow"] * fraction * books[s][end] / spot
        legs[s] = payment(feeds[s], start, end, spot, sign)
        legs[s]["perp"] = "short" if sign == 1 else "long"
        sign *= -1
    finance /= len(symbols)
    borrow /= len(symbols)
    capital = costs["capital"] * fraction
    fees = move["turnover"] * costs["fee"]
    gross = move["gross_bps"]
    needed = fees + finance + borrow + capital - gross
    flows = [leg["funding_bps"] for leg in legs.values()]
    fund = None if None in flows else sum(flows) / len(symbols)
    return dict(entry_ms=start, exit_ms=end, signal_ms=row["signal_ms"], side=row["side"],
                hit_by_entry=row["hit_by_entry"], legs=legs, gross_bps=gross, fee_bps=fees,
                financing_bps=finance, borrow_bps=borrow, capital_bps=capital,
                required_funding_bps=needed, funding_bps=fund,
                net_bps=None if fund is None else fund-needed)


def summary(rows):
    ok = [r for r in rows if r["net_bps"] is not None]

    def mean(group, key):
        return sum(r[key] for r in group) / len(group) if group else None

    return dict(n=len(rows), complete=len(ok), required_bps=mean(rows, "required_funding_bps"),
                mean_net_bps=mean(ok, "net_bps") if len(ok) == len(rows) else None,
                complete_only_bps=mean(ok, "net_bps"),
                reasons=dict(Counter(leg["status"] for r in rows for leg in r["legs"].values()
                                     if leg["status"] != "complete")))


def run(root, four, five, funds, costs):
    if any(not v.is_finite() or v < 0 for v in costs.values()) or costs["fee"] >= 10000:
        raise ValueError("invalid cost assumptions")
    raw = five.read_bytes()
    saved = json.loads(raw, object_pairs_hook=unique)
    doc = research(root, four, saved["lag_hours"])
    if json.dumps(doc, default=str, sort_keys=True) != json.dumps(saved, sort_keys=True):
        raise ValueError("Batch 05 replay mismatch")
    source = (root / "report.json").read_bytes()
    if sha256(source).hexdigest() != doc["batch03_sha256"]:
        raise ValueError("Batch 03 changed")
    assets = json.loads(source, object_pairs_hook=unique)["assets"]
    if not funds.is_dir():
        raise ValueError(f"missing funding directory {funds}")
    paths, feeds, audits, books = {}, {}, {}, {}
    for path in sorted(funds.glob("*/funding-manifest.json")):
        s = json.loads(path.read_bytes(), object_pairs_hook=unique)["symbol"]
        if s in paths:
            raise ValueError(f"duplicate funding source for {s}")
        paths[s] = path.parent
    for s, asset in assets.items():
        feeds[s], audits[s] = load_events(paths.get(s), s, doc, asset["funding"])
        spot = root / (s.removesuffix("USDT").lower()+"-prices") / "spot.csv"
        books[s] = {c.open_time_ms: c.open for c in read_candles(spot, "spot", "1h")}
        if digest(spot) != asset["inputs_sha256"]["spot.csv"]:
            raise ValueError("spot changed")
    series = {}
    with localcontext(prec=50):
        for name, phases in doc["series"].items():
            series[name] = {}
            for phase, part in phases.items():
                out = series[name][phase] = {}
                for h in part["by_hour"]:
                    rows = [attribute(name, r, h, books, feeds, costs) for r in part["observations"]]
                    out[h] = dict(all=summary(rows), unhit=summary([r for r in rows if not r["hit_by_entry"]]),
                                  hit=summary([r for r in rows if r["hit_by_entry"]]), rows=rows)
    return dict(schema="dirac-attribution-v1", batch05_sha256=sha256(raw).hexdigest(),
                costs_bps=costs, audits=audits, series=series, execution_authorized=False,
                trade_recommendations=False, portfolio_pnl=False,
                **{k: doc[k] for k in ("start", "end", "split_utc", "z_threshold", "lag_hours",
                                       "horizon_hours", "quote_asset", "batch03_sha256", "batch04_sha256")})


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("batch03", "batch04", "batch05", "funds", "output"):
        p.add_argument("--"+key, type=Path, required=True)
    for key in ("fee", "finance", "borrow", "capital"):
        p.add_argument("--"+key, required=True)
    a = p.parse_args(argv)
    try:
        costs = {k: decimal_value(getattr(a, k)) for k in ("fee", "finance", "borrow", "capital")}
        doc = run(a.batch03, a.batch04, a.batch05, a.funds, costs)
        write_new(a.output, json.dumps(doc, indent=2, sort_keys=True, default=str)+"\n")
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, DecimalException,
            csv.Error, BadZipFile, CompressionError, OverflowError) as exc:
        p.exit(1, f"attribution failed: {exc}\n")
    h = str(doc["horizon_hours"])
    print("z", doc["z_threshold"], "hold", h+"h", "costs (bps)", {k: str(v) for k,v in costs.items()})
    for s, audit in doc["audits"].items():
        print(s, audit["status"], "missing marks", audit.get("missing_marks", "unknown"))
    print("series           phase     group   covered     need   net-all  net-covered")
    for name, phases in doc["series"].items():
        for phase, result in phases.items():
            if phase == "train":
                continue
            for group in ("all", "unhit"):
                r = result[h][group]
                count = f"{r['complete']}/{r['n']}"
                values = [r[k] for k in ("required_bps", "mean_net_bps", "complete_only_bps")]
                print(f"{name:16} {phase:9} {group:6} {count:>8}",
                      *(f"{v:9.3f}" if v is not None else "      n/a" for v in values))
    print(a.output)


if __name__ == "__main__":
    main()
