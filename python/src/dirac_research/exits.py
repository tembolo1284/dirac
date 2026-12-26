"""Paired offline entry and exit experiments with explicit decision times."""

import argparse
import json
from collections import Counter
from decimal import Decimal as D, localcontext
from hashlib import sha256
from pathlib import Path

from .attribution import attribute, load_events, summary
from .funding_audit import unique
from .history import read_candles, sha256 as digest
from .markouts import HOUR, point, research
from .review_sweep import write_new

COST = dict(fee=D(1), finance=D(500), borrow=D(800), capital=D(80))
STOP = D(5)
MODES = ("lag1", "lag2", "check", "guard", "half", "full")


def premium(books, name, t):
    value = D(0)
    for i, symbol in enumerate(name.split("-")):
        spot, perp = books[symbol]
        value += (-1) ** i * ((perp[t] / spot[t] - 1) * 10000)
    return value


def choose(close, entry, cap, sign, fill, target):
    for h in range(1, cap):
        x = close(entry + h * HOUR)
        if sign * (x - fill) >= STOP:
            return h + 1, "stop"
        if target is not None and sign * (x - target) <= 0:
            return h + 1, "goal"
    return cap, "time"


def evaluate(name, obs, mean, cap, opens, closes, feeds):
    t, side = obs["signal_ms"], obs["side"]
    sign = 1 if side == "high" else -1
    spots = {s: opens[s][0] for s in name.split("-")}

    def close(ms):
        return premium(closes, name, ms)

    def trade(entry, hold, reason, target=None):
        end = entry + hold * HOUR
        move = point(opens, name, side, entry, end)
        row = dict(entry_ms=entry, signal_ms=t, side=side, moves={hold: move},
                   hit_by_entry=None)
        r = attribute(name, row, hold, spots, feeds, COST)
        del r["hit_by_entry"]
        return dict(**r, hours=hold, reason=reason, target_bps=target,
                    entry_order_ms=entry - HOUR, exit_order_ms=end - HOUR,
                    fill_bps=premium(opens, name, entry), pre_bps=-r["required_funding_bps"])

    entry = t + 2 * HOUR
    result = dict(lag1=trade(t + HOUR, cap, "time"), lag2=trade(entry, cap, "time"))
    check = close(t + HOUR)
    if sign * (check - mean) > 0:
        result["check"] = result["lag2"]
        fill = premium(opens, name, entry)
        for mode, target in (("guard", None), ("half", (check + mean) / 2), ("full", mean)):
            h, why = choose(close, entry, cap, sign, fill, target)
            result[mode] = trade(entry, h, why, target)
    return dict(signal_ms=t, recheck_ms=t + HOUR, recheck_bps=check,
                frozen_bps=mean, trades=result)


def stats(events, mode):
    rows = [e["trades"][mode] for e in events if mode in e["trades"]]
    free, serial = -1, []
    for r in rows:
        if r["signal_ms"] >= free:
            serial.append(r)
            free = r["exit_ms"]

    def avg(key):
        return sum(r[key] for r in rows) / len(rows) if rows else None

    return dict(**summary(rows), gross=avg("gross_bps"), pre=avg("pre_bps"),
                hours=avg("hours"), reasons_exit=dict(Counter(r["reason"] for r in rows)),
                per_signal=sum((r["pre_bps"] for r in rows), D(0)) / len(events) if events else None,
                nonoverlap=summary(serial))


def pinned(path, expected):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"changed input {path}")
    return json.loads(raw, object_pairs_hook=unique)


def run(root, four, funds):
    doc = research(root, four, lag=2)
    assets = pinned(root / "report.json", doc["batch03_sha256"])["assets"]
    original = pinned(four, doc["batch04_sha256"])["series"]
    opens, closes, feeds, audits = {}, {}, {}, {}
    for s, asset in assets.items():
        feeds[s], audits[s] = load_events(funds / s, s, doc, asset["funding"])
        opens[s], closes[s] = [], []
        for market in ("spot", "perpetual"):
            path = root / (s[:-4].lower() + "-prices") / (market + ".csv")
            bars = list(read_candles(path, market, "1h"))
            if digest(path) != asset["inputs_sha256"][path.name]:
                raise ValueError(f"changed input {path}")
            opens[s].append({b.open_time_ms: b.open for b in bars})
            closes[s].append({b.available_at_ms: b.close for b in bars})

    cap = doc["horizon_hours"]
    series = {}
    with localcontext(prec=50):
        for name, phases in doc["series"].items():
            series[name] = {}
            for phase, part in phases.items():
                eps = original[name][phase]["episodes"]
                means = {e["entry_ms"]: D(e["target_bps"]) for e in eps}
                events = [evaluate(name, o, means[o["signal_ms"]], cap, opens, closes, feeds)
                          for o in part["observations"]]
                results = {m: stats(events, m) for m in MODES}
                series[name][phase] = dict(signals=len(eps), excluded=part["excluded"],
                                            eligible=len(events), results=results, events=events)
    return dict(schema="dirac-exits-v1", series=series, costs_bps=COST, stop_bps=STOP,
                audits=audits, recheck_hours=1, fill_delay_hours=1, execution_authorized=False,
                portfolio_pnl=False, trade_recommendations=False,
                **{k: doc[k] for k in ("start", "end", "split_utc", "z_threshold", "quote_asset",
                                       "horizon_hours", "batch03_sha256", "batch04_sha256")})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("batch03", "batch04", "funds", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    a = parser.parse_args(argv)
    doc = run(a.batch03, a.batch04, a.funds)
    write_new(a.output, json.dumps(doc, default=str, sort_keys=True, indent=2) + "\n")
    print("test" if doc["split_utc"] else "research", "z", doc["z_threshold"], "cap", doc["horizon_hours"], "hours, bps")
    print("series           mode    n/elig goal stop time     h  gross    pre    per  cover    net")
    for name, phases in doc["series"].items():
        for phase, part in phases.items():
            if phase == "train":
                continue
            for mode, r in part["results"].items():
                n = f"{r['n']}/{part['eligible']}"
                c = Counter(r["reasons_exit"])
                print(f"{name:16} {mode:5} {n:>7} {c['goal']:4} {c['stop']:4} {c['time']:4}",
                      *(f"{r[k]:6.2f}" if r[k] is not None else "   n/a"
                        for k in ("hours", "gross", "pre", "per_signal")),
                      f"{r['complete']:5}", f"{r['mean_net_bps']:.3f}"
                      if r["mean_net_bps"] is not None else "   n/a")
    print(a.output)


if __name__ == "__main__":
    main()
