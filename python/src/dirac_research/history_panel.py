"""Collect and audit Dirac's three hourly spot/perpetual histories."""

import argparse
import csv
import json
import re
import shutil
import tempfile
import time
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from zipfile import BadZipFile
from zlib import error as CompressionError

from .history import SYMBOLS, archive_candles, months, sha256
from .history_audit import MARKETS, audit
from .history_download import BASE, fetch
from .history_normalize import normalize
from .multi_asset import compare
from .review_sweep import write_new

START, END = "2021-01", "2025-12"


def save(path, doc):
    write_new(path, json.dumps(doc, indent=2, sort_keys=True, default=str) + "\n")


def verify(folder, name):
    path = folder / name
    proof = folder / (name + ".CHECKSUM")
    if proof.stat().st_size > 16384:
        raise ValueError(f"oversized checksum in {folder}")
    fields = proof.read_text(encoding="ascii").split()
    if (len(fields) != 2 or fields[1] not in (name, "*" + name)
            or not re.fullmatch("[0-9a-fA-F]{64}", fields[0])
            or sha256(path) != fields[0].lower()):
        raise ValueError(f"invalid checksum or filename in {folder}")
    return fields[0].lower()


def collect(cache, out, symbol, market, month, online):
    name = f"{symbol}-1h-{month}.zip"
    url = f"{BASE}/{MARKETS[market]}/monthly/klines/{symbol}/1h/{name}"
    unit = "us" if market == "spot" and month >= "2025-01" else "ms"
    entry = dict(market=market, symbol=symbol, interval="1h", month=month,
                 timestamp_unit=unit, path=f"archives/{market}/{name}", url=url)
    parent = cache / market
    folder = parent / name[:-4]

    def inspect(directory):
        digest = verify(directory, name)
        rows = []
        for _ in archive_candles(directory / name, entry, quarantine=rows):
            pass
        if rows:
            entry["quarantined"] = rows
            print("QUARANTINE", symbol, month, rows, flush=True)
        return digest

    fresh = not folder.exists()
    if fresh:
        if not online:
            raise FileNotFoundError(f"offline cache miss {folder}")
        parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent) as tmp:
            pair = Path(tmp) / "pair"
            pair.mkdir()
            time.sleep(0.15)
            fetch(url + ".CHECKSUM", pair / (name + ".CHECKSUM"), 16384)
            fetch(url, pair / name, 8 * 1024**2)
            digest = inspect(pair)
            pair.rename(folder)
    else:
        digest = inspect(folder)
    dest = out / "archives" / market
    dest.mkdir(parents=True, exist_ok=True)
    for file in (name, name + ".CHECKSUM"):
        shutil.copyfile(folder / file, dest / file)
    if verify(dest, name) != digest:
        raise ValueError(f"archive changed during copy {name}")
    return dict(entry, sha256=digest), fresh


def build(root, online=False, start=START, end=END):
    calendar = months(start, end)
    root.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="run.", dir=root))
    print("Run", run, flush=True)
    prices, checks = {}, {}
    total = len(SYMBOLS) * len(MARKETS) * len(calendar)
    done = added = 0
    for symbol in SYMBOLS:
        out = prices[symbol] = run / (symbol.removesuffix("USDT").lower() + "-prices")
        entries = []
        for market in MARKETS:
            for month in calendar:
                try:
                    entry, fresh = collect(root / "cache", out, symbol, market, month, online)
                except (OSError, HTTPException, ValueError, BadZipFile,
                        csv.Error, CompressionError, RuntimeError) as exc:
                    error = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else str(exc)
                    save(run / "failure.json", dict(symbol=symbol, market=market, month=month,
                                                   verified=done, error=error))
                    raise ValueError(f"{symbol} {market} {month}: {error}") from exc
                entries.append(entry)
                done += 1
                added += fresh
                if done == 1 or done % 12 == 0 or done == total:
                    print(f"{done}/{total} {symbol} {market} {month} new={added}", flush=True)
        manifest = out / "manifest.json"
        save(manifest, dict(schema="dirac-binance-klines-v1", symbol=symbol, quote_asset="USDT",
                            interval="1h", start=start, end=end, entries=entries))
        for market in MARKETS:
            normalize(manifest, market, out / (market + ".csv"))
        check = checks[symbol] = audit(out, symbol, "1h", start, end)
        check["quarantined"] = [dict(market=e["market"], month=e["month"], **row)
                                for e in entries for row in e.get("quarantined", [])]
        t = check["totals"]
        print(symbol, check["status"], f"{t['paired']}/{t['expected']} paired",
              "spot-only", t["spot_only"], "perp-only", t["perpetual_only"],
              "neither", t["neither"], flush=True)
        for row in check["months"]:
            if row["paired"] != row["expected"]:
                print("Gap", symbol, row, flush=True)

    complete = all(c["status"] == "complete" for c in checks.values())
    save(run / "coverage.json", dict(schema="dirac-panel-v1", start=start, end=end,
                                    archives=done, complete=complete, assets=checks,
                                    execution_authorized=False))
    print(run / "coverage.json", flush=True)
    if not complete:
        return run, False
    doc = compare(prices, {}, start, end)
    for s in prices:
        if doc["assets"][s]["inputs_sha256"] != checks[s]["inputs_sha256"]:
            raise ValueError(f"{s} inputs changed between audits")
    report = run / "report.json"
    save(report, doc)
    print("READY", report, flush=True)
    print("SHA256", sha256(report))
    return run, True


def windows(run):
    """Produce independent reports only for contiguous, fully paired UTC months."""
    info = json.loads((run / "coverage.json").read_bytes())
    bad = {row["month"] for c in info["assets"].values() for row in c["months"]
           if row["paired"] != row["expected"]}
    groups = [[]]
    for month in months(info["start"], info["end"]):
        if month in bad:
            groups.append([])
        else:
            groups[-1].append(month)
    reports = []
    for group in filter(bool, groups):
        first, last = group[0], group[-1]
        target = run / "windows" / f"{first}_{last}"
        prices = {}
        for s, c in info["assets"].items():
            source = run / (s.removesuffix("USDT").lower() + "-prices")
            dest = prices[s] = target / source.name
            manifest = source / "manifest.json"
            if sha256(manifest) != c["inputs_sha256"]["manifest.json"]:
                raise ValueError("manifest changed after audit")
            doc = json.loads(manifest.read_bytes())
            rows = [e for e in doc["entries"] if e["month"] in group]
            for e in rows:
                if e.get("quarantined"):
                    raise ValueError("unexpected exclusion in complete month")
                if e["market"] not in MARKETS:
                    raise ValueError("unexpected market")
                path = Path("archives") / e["market"] / f"{s}-1h-{e['month']}.zip"
                if path.as_posix() != e["path"]:
                    raise ValueError("archive path mismatch")
                (dest / path).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source / path, dest / path)
            doc.update(start=first, end=last, entries=rows)
            save(dest / "manifest.json", doc)
            for market in MARKETS:
                normalize(dest / "manifest.json", market, dest / (market + ".csv"))
        report = target / "report.json"
        save(report, compare(prices, {}, first, last))
        reports.append(dict(start=first, end=last, sha256=sha256(report)))
        print("WINDOW", first, last, target, flush=True)
    save(run / "windows.json", dict(excluded_months=sorted(bad), reports=reports))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--download", action="store_true")
    mode.add_argument("--offline", action="store_true")
    a = p.parse_args(argv)
    try:
        run, ok = build(a.root, a.download)
        if not ok:
            windows(run)
    except (OSError, ValueError, BadZipFile, CompressionError, csv.Error, RuntimeError) as exc:
        p.exit(1, f"STOP - {exc}. No further requests. Verified cache retained.\n")
    if not ok:
        p.exit(3, "INCOMPLETE - gaps recorded. See windows.json. No full-period report.\n")


if __name__ == "__main__":
    main()
