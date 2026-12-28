"""Offline replay of the 08B funding calendar and payment mark coverage."""
import argparse
import csv
import shutil
import tempfile
from decimal import Decimal, localcontext
from pathlib import Path
from zipfile import BadZipFile

from .funding import HEADER, read_funding
from .funding_marks import enrich_marks
from .funding_normalize import normalize_funding
from .funding_panel import H, check_month, read, require, summarize
from .history import month_bounds, months, sha256
from .history_panel import save

SYMS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")


def expected(symbol, month):
    """Frozen 08B observation pattern. Hours from November 1 at 00 UTC."""
    require(symbol in SYMS, "unknown funding calendar")
    lo, hi = month_bounds(month)
    slots = dict.fromkeys(range(lo, hi, 8 * H), 8)
    if (symbol, month) == ("SOLUSDT", "2022-11"):
        # First and last observed UTC hour for each shorter interval label.
        for first, last, step in [(8*24+20, 9*24, 4), (9*24+4, 17*24+8, 2)]:
            for hour in range(first, last + 1, step):
                slots[lo + hour * H] = step
    return slots


def audit_month(symbol, month, rows):
    require(all(e.symbol == symbol for e in rows), "symbol mismatch")
    observed = check_month(rows, month)
    actual = {(e.funding_time_ms + H//2) // H * H: e.interval_hours for e in rows}
    wanted = expected(symbol, month)
    for t in sorted(wanted.keys() | actual.keys()):
        require(wanted.get(t) == actual.get(t),
                f"{symbol} {month} slot {t} expected {wanted.get(t)} got {actual.get(t)}")
    missing = sum(e.payment_mark is None for e in rows)
    held = not observed["fixed_8h"]
    cash = None
    if not missing and not held:
        with localcontext(prec=100):
            cash = sum(e.short_payment(Decimal(1)) for e in rows)
    return dict(events=len(rows), missing_marks=missing, fixed_window_hold=held,
                intervals=observed["intervals"], gross_short_1_unit_usdt=cash)


def join(raw, target, path, symbol):
    if path is None:
        shutil.copyfile(raw, target)
        return None
    require(path.stat().st_size <= 32 * 1024**2, "oversize marks")
    pin = sha256(path)
    records = read(path)
    times = {e.funding_time_ms for e in read_funding(raw)}
    require(isinstance(records, list) and 0 < len(records) <= len(times), "bad mark array")
    for r in records:
        require(isinstance(r, dict) and r.get("symbol") == symbol
                and type(r.get("fundingTime")) is int and r["fundingTime"] in times
                and isinstance(r.get("markPrice"), str) and r["markPrice"],
                "unmatched or empty mark")
    info = enrich_marks(raw, path, target)
    require(pin == info["api_response_sha256"] == sha256(path)
            and info["new_payment_marks"] == len(records), "mark input changed")
    return pin


def replay(panel, symbol, src, temp):
    folder = panel / "all" / symbol
    manifest, csv_path = folder / "funding-manifest.json", folder / "funding.csv"
    pins = src["inputs_sha256"]
    require(set(pins) == {"manifest", "funding"} and sha256(manifest) == pins["manifest"]
            and sha256(csv_path) == pins["funding"], f"{symbol} 08B input changed")
    raw = temp / "replayed.csv"
    meta = normalize_funding(manifest, raw)
    require(sha256(manifest) == pins["manifest"] and sha256(raw) == pins["funding"]
            and meta["symbol"] == symbol and meta["events"] == src["events"]
            and meta["interval_discontinuities"] == src["discontinuities"],
            f"{symbol} archive replay mismatch")
    return raw


def asset(panel, out, symbol, src, calendar, mark_path, gaps):
    target = out / (symbol + ".csv")
    with tempfile.TemporaryDirectory() as tmp:
        raw = replay(panel, symbol, src, Path(tmp))
        mark_hash = join(raw, target, mark_path, symbol)
    events = read_funding(target)
    stats = summarize(events)
    require(stats["interval_counts"] == src["interval_counts"], "interval totals changed")
    monthly, changes = {}, []
    for a, b in zip(events, events[1:]):
        if a.interval_hours != b.interval_hours:
            changes.append(dict(time_ms=b.funding_time_ms, previous_hours=a.interval_hours,
                                label_hours=b.interval_hours,
                                elapsed_ms=b.funding_time_ms - a.funding_time_ms))
    for m in calendar:
        lo, hi = month_bounds(m)
        rows = [e for e in events if lo <= e.funding_time_ms < hi]
        monthly[m] = audit_month(symbol, m, rows)
        require(monthly[m]["intervals"] == src["months"][m]["intervals"],
                f"{symbol} {m} label history changed")
    require(sum(v["events"] for v in monthly.values()) == len(events), "outside panel")
    for e in events:
        if e.payment_mark is None:
            gaps.writerow(e.row())
    return dict(**stats, months=monthly, transitions=changes, marks_sha256=mark_hash,
                csv_sha256=sha256(target), source_discontinuities=src["discontinuities"])


def build(panel, pin, out, marks=None):
    path = panel / "report.json"
    require(sha256(path) == pin, "08B report digest mismatch")
    doc = read(path)
    require(doc["schema"] == "dirac-funding-panel-v1" and set(doc["assets"]) == set(SYMS)
            and (doc["start"], doc["end"]) == ("2021-01", "2025-12"), "wrong 08B panel")
    calendar = months(doc["start"], doc["end"])
    files = {}
    if marks is not None:
        files = {p.stem: p for p in marks.glob("*.json")}
        require(files and set(files) <= set(SYMS), "expected SYMBOL.json files")
    out.mkdir(parents=True, exist_ok=False)
    missing = out / "missing-marks.csv"
    with missing.open("x", encoding="utf-8", newline="") as stream:
        gaps = csv.writer(stream, lineterminator="\n")
        gaps.writerow(HEADER)
        assets = {s: asset(panel, out, s, doc["assets"][s], calendar, files.get(s), gaps)
                  for s in SYMS}
    held = sorted({m for v in assets.values() for m, r in v["months"].items()
                   if r["fixed_window_hold"]})
    require(held == doc["held_months"] and sha256(path) == pin, "08B hold or report changed")
    result = dict(schema="dirac-funding-coverage-v1", source_sha256=pin,
                  start=doc["start"], end=doc["end"], assets=assets, held_months=held,
                  missing_csv_sha256=sha256(missing), pattern="MATCH_08B_OBSERVED",
                  execution_authorized=False, portfolio_pnl=False, trade_recommendations=False)
    save(out / "report.json", result)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--panel", type=Path, required=True)
    p.add_argument("--sha256", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--marks", type=Path)
    args = p.parse_args()
    try:
        doc = build(args.panel, args.sha256, args.out, args.marks)
    except (OSError, ValueError, TypeError, KeyError, BadZipFile) as error:
        p.exit(1, f"Funding coverage stopped: {error}\n")
    for s, v in doc["assets"].items():
        print(s, v["events"], "events", v["interval_counts"], "missing marks", v["missing_marks"])
        for change in v["transitions"]:
            print("Transition", s, change)
    print(doc["pattern"], "fixed-window holds", doc["held_months"])


if __name__ == "__main__":
    main()
