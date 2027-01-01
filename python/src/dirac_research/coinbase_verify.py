"""Independent offline check of the frozen Coinbase BTC-USD 2B dataset.

Hash rows in time order as start_ms,low,high,open,close,volume with LF.
Use integers or reduced n/d fractions. The weekly digest selects all five
fields at the 781 required times. No signal, return or position is computed.
"""
import argparse
import json
import re
from datetime import UTC, datetime
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

H = 3600
FIELDS = ("low", "high", "open", "close", "volume")
GAPS = {1677952800+i*H for i in range(3)} | {1761408000+i*H for i in range(5)}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(path, pin):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == pin, f"digest mismatch {path.name}")
    return data


def schedule():
    def midnight(y, m, d):
        return int(datetime(y, m, d, tzinfo=UTC).timestamp())

    weeks = range(midnight(2021, 1, 4), midnight(2025, 12, 29), 7*24*H)
    sundays = range(midnight(2020, 12, 28)-H, weeks[-1], 7*24*H)
    required = set(sundays) | {m+h*H for m in weeks for h in (1, 73)}
    holds = {m+h*H for m in weeks for h in range(1, 73)}
    grid = range(min(required), max(required)+H, H)
    check((len(grid), len(required), len(holds)) == (43755, 781, 18720), "calendar")
    return grid, required, holds


def decode(data, a, b):
    rows = json.loads(data.decode("utf8"), parse_float=Fraction)
    check(type(rows) is list and 0 < len(rows) <= 300, f"page size {a}")
    seen = set()
    for i, row in enumerate(rows, 1):
        check(type(row) is list and len(row) == 6, f"row shape {a}/{i}")
        t, lo, hi, op, cl, vol = row
        check(type(t) is int and t % H == 0 and a <= t <= b and t not in seen,
              f"timestamp {a}/{i}")
        seen.add(t)
        check(all(type(x) in (int, Fraction) for x in row[1:]), f"number {t}")
        check(0 < lo <= min(op, cl) <= max(op, cl) <= hi and vol > 0, f"OHLCV {t}")
        yield i, t, tuple(row[1:])


def rebuild(root, pages, grid):
    bars, edges = {}, {}
    drops = ["page_start_ms,row_1based,start_ms,reasons"]
    starts = range(grid.start, grid.stop, 240*H)
    for p, a in zip(pages, starts, strict=True):
        b = min(a+240*H, grid.stop)
        check((p["start_ms"], p["end_exclusive_ms"]) == (1000*a, 1000*b), "window")
        folder = root/str(1000*a)
        check((folder/"meta.json").read_bytes() == (json.dumps(p, indent=2, sort_keys=True)+"\n").encode(),
              f"metadata {a}")
        body = read(folder/"body.json", p["sha256"])
        rows = list(decode(body, a, b))
        check(len(rows) == p["rows"] and len(body) == p["bytes"], f"page counts {a}")
        for i, t, v in rows:
            if t == b:
                edges[t] = v
                reason = "outside_history|at_end" if b == grid.stop else "at_end"
                drops.append(f"{1000*a},{i},{1000*t},{reason}")
            else:
                bars[t] = v
    check(len(edges) == len(starts) and grid.stop in edges, "boundary count")
    for t, v in edges.items():
        check(t == grid.stop or bars.get(t) == v, f"boundary conflict {t}")
    return bars, ("\n".join(drops)+"\n").encode()


def compare(data, bars, required):
    lines = iter(data.decode("ascii").splitlines())
    check(next(lines, None) == "start_ms,end_exclusive_ms,low,high,open,close,volume", "header")
    full, weekly = sha256(), sha256()
    for t, line in zip(sorted(bars), lines, strict=True):
        parts = line.split(",")
        check(len(parts) == 7 and parts[:2] == [str(t*1000), str((t+H)*1000)], f"clock {t}")
        for key, text, x in zip(FIELDS, parts[2:], bars[t], strict=True):
            check(re.fullmatch(r"(0|[1-9][0-9]*)(\.[0-9]*[1-9])?", text)
                  and Fraction(text) == x, f"value mismatch {t} {key}")
        record = (",".join(map(str, (t*1000, *bars[t])))+"\n").encode("ascii")
        full.update(record)
        if t in required:
            weekly.update(record)
    return full.hexdigest(), weekly.hexdigest()


def verify(root, published, inventory, report, plan):
    inv = json.loads(read(root/"inventory.json", inventory))
    audit = json.loads(read(published/"report.json", report))
    for doc in (inv, audit):
        check(doc["plan_sha256"] == plan and doc["execution_authorized"] is False
              and doc["strategy_evaluated"] is False, "scope")
    check(inv["schema"] == "dirac.coinbase-raw.v1" and audit["schema"] == "dirac.coinbase-audit.v1"
          and audit["inventory_sha256"] == inventory, "lineage")
    grid, need, holds = schedule()
    bars, excluded = rebuild(root, inv["pages"], grid)
    check(set(bars) == set(grid)-GAPS and need <= bars.keys() and holds <= bars.keys(), "gaps")
    check(audit["issues_ms"] == {"missing": sorted(1000*t for t in GAPS)}
          and audit["status"] == "REVIEW" and audit["coverage"] == "COMPLETE"
          and audit["blocked_weeks_ms"] == {} and audit["required_unusable_ms"] == [], "audit")
    counts = audit["counts"]
    check((counts["usable"], counts["excluded_rows"], counts["raw_rows"],
           counts["required_usable"], counts["complete_weeks"]) ==
          (len(bars), 183, len(bars)+183, len(need), 260), "counts")
    pins = audit["sha256"]
    check(read(published/"exclusions.csv", pins["exclusions.csv"]) == excluded, "exclusions")
    full, weekly = compare(read(published/"hours.csv", pins["hours.csv"]), bars, need)
    return dict(schema="dirac.coinbase-verified.v1", product="BTC-USD", interval_s=H,
                inventory_sha256=inventory, report_sha256=report, plan_sha256=plan,
                hours_sha256=pins["hours.csv"], exclusions_sha256=pins["exclusions.csv"],
                values_sha256=full, weekly_values_sha256=weekly, hours=len(bars),
                fields_verified=len(bars)*5, required_hours=len(need), holding_hours=len(holds),
                excluded_rows=183, duplicate_boundaries=182, complete_weeks=260,
                missing_ms=sorted(t*1000 for t in GAPS), archive="REVIEW", coverage="COMPLETE",
                strategy_evaluated=False, execution_authorized=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    for name in ("root", "published"):
        cli.add_argument(name, type=Path)
    for name in ("inventory", "report", "plan"):
        cli.add_argument(name)
    print(json.dumps(verify(**vars(cli.parse_args())), sort_keys=True, indent=2))
