"""Offline BTC-USD archive normalization and weekly coverage only."""
import argparse
import json
from collections import Counter, defaultdict
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from . import coinbase_archive as ca, weekly_protocol as w
from .funding_panel import require

H = 3_600_000


def calendar():
    slots = {t: {t-169*H, t-H, t+H, t+73*H}
             for t in range(1609718400000, 1609718400000+260*168*H, 168*H)}
    need = set.union(*slots.values())
    require(list(slots) == list(w.calendar("history")) and len(need) == 781
            and sorted(need) == w.hours(slots), "weekly calendar changed")
    return slots


def pages(root, pin):
    data = ca.archive(root, fetch=False)
    require(sha256(data).hexdigest() == pin, "inventory pin mismatch")
    for p in json.loads(data)["pages"]:
        a = p["start_ms"]
        raw = (root / str(a) / "body.json").read_bytes()
        require(sha256(raw).hexdigest() == p["sha256"], f"page changed {a}")
        yield a, p["end_exclusive_ms"], json.loads(raw, parse_float=Decimal)


def number(x):
    if not x:
        return "0"
    x = Decimal(x)
    require(abs(x.adjusted()) <= 30, "decimal magnitude outside research bounds")
    s = format(x, "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def scan(source, slots):
    need = set.union(*slots.values())
    start, end = min(need), max(need)+H
    grid = set(range(start, end, H))
    seen = defaultdict(list)
    issues = defaultdict(set)
    counts = Counter(raw_rows=0, identical_repeats=0, at_page_end=0,
                     before_page=0, after_page=0, outside_history=0)
    cursor = start
    for a, b, rows in source:
        require(a == cursor and a < b <= end and b % H == 0, "bad page schedule")
        cursor = b
        counts["pages"] += 1
        for i, row in enumerate(rows, 1):
            require(type(row) is list and len(row) == 6 and type(row[0]) is int,
                    f"bad candle at {a}/{i}")
            t = row[0]*1000
            values = tuple(row[1:])
            require(all(type(x) is int or type(x) is Decimal and x.is_finite()
                        for x in values), f"bad number at {a}/{i}")
            counts["raw_rows"] += 1
            counts["at_page_end"] += t == b
            counts["before_page"] += t < a
            counts["after_page"] += t > b
            counts["outside_history"] += not start <= t < end
            seen[t].append((a, b, i, values))
    require(cursor == end, "short page schedule")

    good = set()
    hours = ["start_ms,end_exclusive_ms,low,high,open,close,volume"]
    excluded = ["page_start_ms,row_1based,start_ms,reasons"]
    for t, group in sorted(seen.items()):
        bad = []
        if t % H:
            bad.append("off_grid")
        if len({a for a, _, _, _ in group}) < len(group):
            bad.append("same_page_repeat")
        distinct = {v for _, _, _, v in group}
        counts["identical_repeats"] += len(group)-len(distinct)
        if len(distinct) > 1:
            bad.append("conflict")
        for lo, hi, op, cl, vol in distinct:
            if not (0 < lo <= op <= hi and lo <= cl <= hi):
                bad.append("bad_ohlc")
            if vol <= 0:
                bad.append("zero_volume" if vol == 0 else "negative_volume")
        if t in grid and not any(a <= t < b for a, b, _, _ in group):
            bad.append("overlap_only")
        for reason in set(bad):
            issues[reason].add(t)
        for a, b, i, values in group:
            tags = sorted(set(bad))
            if not start <= t < end:
                tags.append("outside_history")
            if not a <= t < b:
                tags.append("before_page" if t < a else "at_end" if t == b else "after_page")
            if tags:
                excluded.append(f"{a},{i},{t}," + "|".join(tags))
            else:
                good.add(t)
                hours.append(",".join([str(t), str(t+H), *map(number, values)]))

    missing = grid-seen.keys()
    if missing:
        issues["missing"] = missing
    blocked = {str(t): sorted(s-good) for t, s in slots.items() if s-good}
    counts.update(expected=len(grid), usable=len(good), missing=len(missing),
                  excluded_rows=len(excluded)-1, required=len(need),
                  required_usable=len(need & good), complete_weeks=len(slots)-len(blocked))
    require(len(good) == len(hours)-1 and len(good)+len(excluded)-1 == counts["raw_rows"],
            "row reconciliation failed")
    review = issues or counts["after_page"] or counts["before_page"]
    report = dict(start_ms=start, end_exclusive_ms=end, counts=dict(counts),
                  status="REVIEW" if review else "CLEAN",
                  coverage="INCOMPLETE" if blocked else "COMPLETE",
                  issues_ms={k: sorted(v) for k, v in issues.items()},
                  required_unusable_ms=sorted(need-good), blocked_weeks_ms=blocked)
    return report, {"hours.csv": ("\n".join(hours)+"\n").encode(),
                    "exclusions.csv": ("\n".join(excluded)+"\n").encode()}


def audit(root, pin, out):
    require(not out.resolve().is_relative_to(root.resolve()), "output inside archive")
    report, files = scan(pages(root, pin), calendar())
    report.update(schema="dirac.coinbase-audit.v1", inventory_sha256=pin,
                  plan_sha256=ca.PLAN, strategy_evaluated=False, execution_authorized=False,
                  sha256={k: sha256(v).hexdigest() for k, v in files.items()})
    out.mkdir()
    for name, data in files.items():
        (out/name).write_bytes(data)
    (out/"report.json").write_bytes(ca.encode(report))
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("root", type=Path)
    cli.add_argument("pin")
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    r = audit(args.root, args.pin, args.out)
    print("Archive", r["status"], "| weekly coverage", r["coverage"])
    print("Counts", json.dumps(r["counts"], sort_keys=True))
    print("Issues", {k: len(v) for k, v in sorted(r["issues_ms"].items())})
    print("Unusable required hours", len(r["required_unusable_ms"]))
    print("Affected weeks", len(r["blocked_weeks_ms"]))
    print("Hours SHA256", r["sha256"]["hours.csv"])
    raise SystemExit(3 if r["status"] == "REVIEW" else 0)
