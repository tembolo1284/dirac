"""Offline funding audit for a declared fixed UTC schedule."""

import argparse
import csv
import json
import sys
from decimal import Decimal, DecimalException, Inexact, localcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from .funding import read_funding
from .funding_marks import enrich_marks
from .funding_normalize import INTERVAL_TOLERANCE_MS, normalize_funding
from .history import RESEARCH_SYMBOLS, month_bounds, sha256
from .review_sweep import write_new


def unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key: {key}")
        obj[key] = value
    return obj


def coverage(events, begin, end, hours):
    if type(hours) is not int or hours <= 0 or 24 % hours:
        raise ValueError("hours must be a positive divisor of 24")
    step = hours * 3_600_000
    expected = range(begin, end, step)
    seen = set()
    conflicts = []
    unmarked = []
    for event in events:
        t = event.funding_time_ms
        slot = begin + ((t - begin + step // 2) // step) * step
        if not begin <= t < end or slot not in expected:
            raise ValueError(f"event outside requested schedule: {t}")
        if abs(t - slot) > INTERVAL_TOLERANCE_MS:
            raise ValueError(f"event off schedule: {t}")
        if slot in seen:
            raise ValueError(f"two events occupy slot {slot}")
        seen.add(slot)
        if event.interval_hours != hours:
            conflicts.append(t)
        if event.payment_mark is None:
            unmarked.append(t)

    missing = [slot for slot in expected if slot not in seen]
    schedule_ok = not missing and not conflicts
    total = None
    if schedule_ok and not unmarked:
        with localcontext() as ctx:
            ctx.prec = 80
            ctx.traps[Inexact] = True
            total = sum((e.short_payment(Decimal(1)) for e in events), Decimal(0))

    return {
        "expected_events": len(expected),
        "observed_events": len(events),
        "schedule_complete": schedule_ok,
        "missing_slots_ms": missing,
        "interval_conflicts_ms": conflicts,
        "missing_marks": len(unmarked),
        "first_unmarked_ms": unmarked[0] if unmarked else None,
        "gross_short_usdt_per_base": None if total is None else str(total),
        "status": "complete" if total is not None else "incomplete",
    }


def audit(root, symbol, start, end, hours, response=None):
    begin, stop = month_bounds(start)[0], month_bounds(end)[1]
    if symbol not in RESEARCH_SYMBOLS or begin >= stop:
        raise ValueError("invalid symbol or date range")
    manifest = root / "funding-manifest.json"
    funding = root / "funding.csv"
    inputs = {"manifest": manifest, "funding": funding}
    if response is not None:
        inputs["response"] = response
    hashes = {k: sha256(p) for k, p in inputs.items()}
    doc = json.loads(manifest.read_bytes(), object_pairs_hook=unique)
    scope = dict(symbol=symbol, start=start, end=end)
    if not isinstance(doc, dict) or any(doc.get(k) != v for k, v in scope.items()):
        raise ValueError("funding manifest scope mismatch")
    for entry in doc["entries"]:
        name = f"{symbol}-fundingRate-{entry['month']}.zip"
        if entry["path"] != f"archives/{name}":
            raise ValueError("unexpected funding archive path")

    with TemporaryDirectory() as tmp:
        raw = Path(tmp) / "raw.csv"
        normalize_funding(manifest, raw)
        if sha256(raw) != hashes["funding"]:
            raise ValueError("funding.csv differs from verified archives")
        events = read_funding(raw)
        if response is not None:
            if response.stat().st_size > 32 * 1024**2:
                raise ValueError("funding response too large")
            records = json.loads(response.read_bytes(), object_pairs_hook=unique)
            times = {e.funding_time_ms for e in events}
            if not isinstance(records, list) or any(
                not isinstance(r, dict) or r.get("symbol") != symbol
                or type(r.get("fundingTime")) is not int
                or r["fundingTime"] not in times for r in records
            ):
                raise ValueError("response contains an unmatched event")
            marked = Path(tmp) / "marked.csv"
            enrich_marks(raw, response, marked)
            events = read_funding(marked)

    if hashes != {k: sha256(p) for k, p in inputs.items()}:
        raise ValueError("inputs changed during audit")
    return {
        "schema": "dirac-funding-audit-v1",
        **scope,
        "interval_hours": hours,
        "slot_tolerance_ms": INTERVAL_TOLERANCE_MS,
        "inputs_sha256": hashes,
        **coverage(events, begin, stop, hours),
        "trade_recommendations": False,
        "execution_authorized": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--symbol", choices=RESEARCH_SYMBOLS, required=True)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--hours", type=int, required=True)
    parser.add_argument("--response", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    a = parser.parse_args(argv)
    try:
        doc = audit(a.root, a.symbol, a.start, a.end, a.hours, a.response)
        write_new(a.output, json.dumps(doc, indent=2, sort_keys=True) + "\n")
    except (OSError, ValueError, KeyError, TypeError, csv.Error, BadZipFile,
            DecimalException, RuntimeError) as exc:
        parser.exit(1, f"funding audit failed: {exc}\n")
    print(f"{doc['status']}: {doc['observed_events']}/{doc['expected_events']} "
          f"events, {doc['missing_marks']} missing marks. {a.output}")
    return 0 if doc["status"] == "complete" else 3


if __name__ == "__main__":
    sys.exit(main())
