"""Batch 08B. Preserve observed rates and export compatible joint windows."""
import argparse
import json
import shutil
import tempfile
import time
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from zipfile import ZipFile
from decimal import localcontext
from pathlib import Path

from .funding import archive_events, read_funding
from .funding_audit import unique
from .funding_marks import enrich_marks
from .funding_normalize import INTERVAL_TOLERANCE_MS, normalize_funding
from .history import SYMBOLS, month_bounds, months, sha256
from .history_download import BASE, fetch
from .history_normalize import normalize
from .history_panel import START, END, MARKETS, save, verify
from .multi_asset import compare

H = 3_600_000


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def check_month(events, month):
    first, end = month_bounds(month)
    grid = set(range(first, end, 8 * H))
    seen, changes = set(), []
    previous = None
    for e in events:
        t, h = e.funding_time_ms, e.interval_hours
        slot = (t + H // 2) // H * H
        require(h in (1, 2, 4, 8) and first <= t < end and first <= slot < end
                and slot % (h * H) == 0 and abs(slot - t) <= INTERVAL_TOLERANCE_MS,
                f"{month} invalid funding slot {t} interval {h}")
        require(slot not in seen, f"duplicate slot {slot}")
        if h != previous:
            changes.append([t, h])
        seen.add(slot)
        previous = h
    return dict(fixed_8h=seen == grid and previous == 8 and len(changes) == 1,
                missing_8h_slots_ms=sorted(grid - seen), extra_slots_ms=sorted(seen - grid),
                intervals=changes)


def collect(cache, symbol, month, online):
    key = f"{symbol}-fundingRate-{month}"
    name = key + ".zip"
    url = f"{BASE}/futures/um/monthly/fundingRate/{symbol}/{name}"
    entry = dict(symbol=symbol, month=month, timestamp_unit="ms",
                 path="archives/" + name, url=url)
    dest = cache / key

    def inspect(folder):
        entry["sha256"] = verify(folder, name)
        with ZipFile(folder / name) as z:
            require(z.namelist() == [key + ".csv"], f"wrong funding CSV for {key}")
        rows = list(archive_events(folder / name, entry))
        return check_month(rows, month)

    if dest.exists():
        return entry, inspect(dest)
    require(online, f"offline cache miss {key}")
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as temp:
        pair = Path(temp) / "pair"
        pair.mkdir()
        time.sleep(0.15)
        fetch(url + ".CHECKSUM", pair / (name + ".CHECKSUM"), 16384)
        fetch(url, pair / name, 64 * 1024**2)
        check = inspect(pair)
        pair.rename(dest)
    return entry, check


def summarize(events):
    with localcontext(prec=100):
        rates = [e.funding_rate * 10000 for e in events]
        return dict(events=len(rates), positive=sum(r > 0 for r in rates),
                    negative=sum(r < 0 for r in rates), zero=rates.count(0),
                    interval_counts=dict(Counter(str(e.interval_hours) for e in events)),
                    missing_marks=sum(e.payment_mark is None for e in events),
                    min_bps=min(rates), max_bps=max(rates), sum_observed_bps=sum(rates))


def bundle(cache, dest, symbol, entries, marks):
    first, last = entries[0]["month"], entries[-1]["month"]
    manifest, csv = dest / "funding-manifest.json", dest / "funding.csv"
    (dest / "archives").mkdir(parents=True)
    for e in entries:
        path = dest / e["path"]
        folder = cache / path.stem
        for name in (path.name, path.name + ".CHECKSUM"):
            shutil.copyfile(folder / name, path.parent / name)
        require(verify(path.parent, path.name) == e["sha256"], "archive changed")
    save(manifest, dict(schema="dirac-binance-funding-v1", symbol=symbol, quote_asset="USDT",
                        product="linear-perpetual", start=first, end=last, entries=entries))
    meta = normalize_funding(manifest, csv)
    events = read_funding(csv)
    hashes = dict(manifest=sha256(manifest), funding=sha256(csv))
    if marks:
        api, marked = dest / "funding-api.json", dest / "marked.csv"
        times = {e.funding_time_ms for e in events}
        require(all(r["symbol"] == symbol and type(r["fundingTime"]) is int
                    and r["fundingTime"] in times for r in marks), "unmatched payment mark")
        save(api, marks)
        enrich_marks(csv, api, marked)
        events = read_funding(marked)
        hashes["response"] = sha256(api)
    return events, dict(**summarize(events), inputs_sha256=hashes,
                        discontinuities=meta["interval_discontinuities"])


def groups(calendar, skip):
    current = []
    for m in calendar:
        if m in skip:
            if current:
                yield current
            current = []
        else:
            current.append(m)
    if current:
        yield current


def price_index(root):
    info, idx = read(root / "coverage.json"), read(root / "windows.json")
    require(info["schema"] == "dirac-panel-v1" and info["start"] == START
            and info["end"] == END and set(info["assets"]) == set(SYMBOLS),
            "wrong price panel")
    calendar = months(START, END)
    bad = set()
    for a in info["assets"].values():
        require([r["month"] for r in a["months"]] == calendar, "bad price calendar")
        bad.update(r["month"] for r in a["months"] if r["paired"] != r["expected"])
    blocks = list(groups(calendar, bad))
    require(idx["excluded_months"] == sorted(bad) and len(idx["reports"]) == len(blocks)
            and blocks, "price window index mismatch")
    result = []
    for period, ref in zip(blocks, idx["reports"], strict=True):
        a, b = period[0], period[-1]
        folder = root / "windows" / f"{a}_{b}"
        report = folder / "report.json"
        require((ref["start"], ref["end"]) == (a, b) and sha256(report) == ref["sha256"],
                "price report mismatch")
        doc = read(report)
        require(doc["schema"] == "dirac-multi-asset-v1" and (doc["start"], doc["end"]) == (a, b)
                and set(doc["assets"]) == set(SYMBOLS), "price scope mismatch")
        for s in SYMBOLS:
            src = folder / (s[:-4].lower() + "-prices")
            require(doc["assets"][s]["inputs_sha256"] == {
                f: sha256(src / f) for f in ("manifest.json", "spot.csv", "perpetual.csv")
            }, "price input mismatch")
        result.append((period, folder, doc, ref["sha256"]))
    return result


def prices(src, dest, symbol, period, pin):
    manifest = src / "manifest.json"
    doc = read(manifest)
    require(sha256(manifest) == pin, "price manifest changed")
    entries = [e for e in doc["entries"] if e["month"] in period]
    for e in entries:
        m, market = e["month"], e["market"]
        require(market in MARKETS and not e.get("quarantined"), "invalid price row")
        path = Path("archives") / market / f"{symbol}-1h-{m}.zip"
        require(e["path"] == path.as_posix(), "bad price path")
        (dest / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / path, dest / path)
    doc.update(start=period[0], end=period[-1], entries=entries)
    save(dest / "manifest.json", doc)
    for market in MARKETS:
        normalize(dest / "manifest.json", market, dest / (market + ".csv"))


def build(root, panel, online=False, marks=None):
    pins = {f: sha256(panel / f) for f in ("coverage.json", "windows.json")}
    blocks = price_index(panel)
    root.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="run.", dir=root))
    print("Run", run, flush=True)
    cache = root / "cache"
    calendar = months(START, END)
    held, records, archives, assets, outputs = set(), {}, {}, {}, []
    if marks is not None:
        require(any((marks / (s + ".json")).is_file() for s in SYMBOLS), "no local mark files")
    for s in SYMBOLS:
        rows, checks = {}, {}
        for i, m in enumerate(calendar, 1):
            try:
                rows[m], checks[m] = collect(cache, s, m, online)
            except Exception as exc:
                raise ValueError(f"{s} {m}: {exc}") from exc
            if not checks[m]["fixed_8h"]:
                held.add(m)
                print("HOLD", s, m, checks[m]["intervals"])
            if i % 12 == 0:
                print(s, i, "/", len(calendar), flush=True)
        archives[s] = rows
        path = marks / (s + ".json") if marks else None
        raw = []
        if path and path.is_file():
            require(path.stat().st_size <= 32 * 1024**2, "oversize mark file")
            raw = read(path)
            require(isinstance(raw, list) and len(raw) <= 100000, "invalid mark array")
        records[s] = raw
        events, summary = bundle(cache, run / "all" / s, s, list(rows.values()), raw)
        for m in calendar:
            lo, hi = month_bounds(m)
            checks[m].update(summarize([e for e in events if lo <= e.funding_time_ms < hi]))
        assets[s] = dict(**summary, months=checks)
        print(s, summary["events"], "events", summary["interval_counts"],
              "observed sum bps", summary["sum_observed_bps"], "missing marks", summary["missing_marks"])
    for period, folder, doc, digest in blocks:
        for part in groups(period, held):
            a, b = part[0], part[-1]
            target = run / "windows" / f"{a}_{b}"
            books, funds = {}, {}
            for s in SYMBOLS:
                sub = s[:-4].lower() + "-prices"
                books[s] = target / sub
                prices(folder / sub, books[s], s, part, doc["assets"][s]["inputs_sha256"]["manifest.json"])
                funds[s] = (target / "funds" / s, 8)
                lo, hi = month_bounds(a)[0], month_bounds(b)[1]
                subset = [r for r in records[s] if lo <= r["fundingTime"] < hi]
                bundle(cache, funds[s][0], s, [archives[s][m] for m in part], subset)
            report = compare(books, funds, a, b)
            require(all(x["funding"]["schedule_complete"] for x in report["assets"].values()),
                    "incomplete export schedule")
            save(target / "report.json", report)
            outputs.append(dict(start=a, end=b, price_report_sha256=digest,
                                sha256=sha256(target / "report.json")))
            print("WINDOW", a, b, flush=True)
    require(outputs, "no shared fixed-interval window")
    require(pins == {f: sha256(panel / f) for f in pins}, "price index changed")
    save(run / "report.json", dict(schema="dirac-funding-panel-v1", start=START, end=END,
         archives=len(calendar) * len(SYMBOLS), price_sha256=pins, assets=assets,
         held_months=sorted(held), windows=outputs, portfolio_pnl=False,
         execution_authorized=False, trade_recommendations=False))
    return run


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--prices", required=True, type=Path)
    p.add_argument("--root", type=Path, default=Path.home() / "dirac-data/batch08b")
    p.add_argument("--marks", type=Path)
    p.add_argument("--download", action="store_true")
    p.add_argument("--replay", action="store_true")
    a = p.parse_args()
    try:
        first = build(a.root, a.prices, a.download, a.marks)
        digest = sha256(first / "report.json")
        if a.replay:
            with tempfile.TemporaryDirectory(dir=a.root) as tmp:
                (Path(tmp) / "cache").symlink_to((a.root / "cache").resolve(), target_is_directory=True)
                with redirect_stdout(StringIO()):
                    second = build(Path(tmp), a.prices, False, a.marks)
                require(sha256(second / "report.json") == digest, "offline replay mismatch")
            print("PASS offline replay")
        print("Funding report", first / "report.json", digest)
    except Exception as exc:
        p.exit(1, f"STOP - {exc}. Verified cache retained.\n")


if __name__ == "__main__":
    main()
