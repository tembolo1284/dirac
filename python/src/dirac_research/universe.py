"""Audit a selected universe and export contiguous, fully paired research windows."""
import argparse
import csv
import shutil
import tempfile
import time
from http.client import HTTPException
from itertools import combinations
from pathlib import Path
from zipfile import BadZipFile, ZipFile
from zlib import error as CompressionError

from . import funding_panel as fp, history_panel as hp
from .funding import archive_events
from .funding_normalize import normalize_funding
from .funding_panel import H, read, require
from .history import (RESEARCH_SYMBOLS, SYMBOLS, OffGridClose, archive_candles,
                      month_bounds, months, sha256)
from .multi_asset import compare

KINDS = ("spot", "perpetual", "funding")


def pinned(path, digest):
    require(sha256(path) == digest, f"changed input {path}")
    return read(path)


def baseline(prices, funds, pin, symbols):
    old = set(symbols) & set(SYMBOLS)
    if not old:
        return {}
    require(prices and funds and pin, "core assets require --prices --funds --pin")
    b = pinned(funds / "report.json", pin)
    a = pinned(prices / "coverage.json", b["price_sha256"]["coverage.json"])
    require(a["schema"] == "dirac-panel-v1" and b["schema"] == "dirac-funding-panel-v1",
            "wrong baseline")
    refs = {}
    for s in sorted(old):
        p = prices / (s[:-4].lower() + "-prices")
        f = funds / "all" / s
        for base, file, digest in [
            (p, "manifest.json", a["assets"][s]["inputs_sha256"]["manifest.json"]),
            (f, "funding-manifest.json", b["assets"][s]["inputs_sha256"]["manifest"])
        ]:
            doc = pinned(base / file, digest)
            require(doc["symbol"] == s, "baseline symbol changed")
            for e in doc["entries"]:
                key = s, e.get("market", "funding"), e["month"]
                require(e["symbol"] == s and key not in refs, "ambiguous baseline")
                refs[key] = base, e
    return refs


def source(cache, refs, s, k, m, online):
    if s in SYMBOLS:
        base, e = refs[s, k, m]
        path = (base / e["path"]).resolve(strict=True)
        require(path.is_relative_to(base.resolve()) and sha256(path) == e["sha256"],
                f"wrong baseline archive {path}")
        return path, e
    if k == "funding":
        stem = f"{s}-fundingRate-{m}"
        url = f"{hp.BASE}/futures/um/monthly/fundingRate/{s}/{stem}.zip"
        e = dict(path=f"archives/{stem}.zip", timestamp_unit="ms")
    else:
        stem = f"{s}-1h-{m}"
        url = f"{hp.BASE}/{hp.MARKETS[k]}/monthly/klines/{s}/1h/{stem}.zip"
        unit = "us" if k == "spot" and m >= "2025-01" else "ms"
        e = dict(path=f"archives/{k}/{stem}.zip", market=k, interval="1h", timestamp_unit=unit)
    name = stem + ".zip"
    folder = cache / k / stem

    def verify(d):
        digest = hp.verify(d, name)
        with ZipFile(d / name) as z:
            require(z.namelist() == [stem + ".csv"], f"wrong CSV for {stem}")
        return digest

    if not folder.exists():
        require(online, f"offline cache miss {stem} {k}")
        folder.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
            pair = Path(tmp) / "pair"
            pair.mkdir()
            time.sleep(0.2)
            hp.fetch(url + ".CHECKSUM", pair / (name + ".CHECKSUM"), 16384)
            hp.fetch(url, pair / name, 64 * 1024**2 if k == "funding" else 8 * 1024**2)
            verify(pair)
            pair.rename(folder)
    return folder / name, dict(e, url=url, symbol=s, month=m, sha256=verify(folder))


def inspect(inputs, m):
    lo, hi = month_bounds(m)
    expected = (hi - lo) // H
    times, errors = {}, {}
    for k in ("spot", "perpetual"):
        try:
            times[k] = {c.open_time_ms for c in archive_candles(*inputs[k])}
        except OffGridClose as exc:
            errors[k] = str(exc)
    paired = None if errors else len(times["spot"] & times["perpetual"])
    events = list(archive_events(*inputs["funding"]))
    try:
        check = fp.check_month(events, m)
    except ValueError as exc:
        errors["funding"] = str(exc)
        check = dict(fixed_8h=False)
    for path, entry in inputs.values():
        require(sha256(path) == entry["sha256"], f"archive changed {path.name}")
    return dict(expected=expected, paired=paired, errors=errors,
                hashes={k: e["sha256"] for k, (_, e) in inputs.items()},
                prices_ok=paired == expected, funding=dict(**check, **fp.summarize(events)))


def periods(assets, names, calendar, fixed):
    skip = {m for s in names for m in calendar
            if not assets[s][m]["prices_ok"] or (fixed and not assets[s][m]["funding"]["fixed_8h"])}
    return list(fp.groups(calendar, skip))


def export(out, sources, names, group, fixed):
    a, b = group[0], group[-1]
    target = out / "windows" / f"{a}_{b}"
    books, funds = {}, {}
    for s in names:
        p = books[s] = target / (s[:-4].lower() + "-prices")
        f = target / "funds" / s
        price_rows, rate_rows = [], []
        for m in group:
            for k in (KINDS if fixed else KINDS[:2]):
                path, e = sources[s, m][k]
                dest = (f if k == "funding" else p) / e["path"]
                require(dest.resolve().is_relative_to(target.resolve()), "unsafe path")
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)
                (rate_rows if k == "funding" else price_rows).append(e)
        scope = dict(symbol=s, quote_asset="USDT", start=a, end=b)
        hp.save(p / "manifest.json", dict(scope, schema="dirac-binance-klines-v1",
                                          interval="1h", entries=price_rows))
        for market in hp.MARKETS:
            hp.normalize(p / "manifest.json", market, p / (market + ".csv"))
        if fixed:
            hp.save(f / "funding-manifest.json", dict(scope, schema="dirac-binance-funding-v1",
                                                     product="linear-perpetual", entries=rate_rows))
            normalize_funding(f / "funding-manifest.json", f / "funding.csv")
            funds[s] = f, 8
    doc = compare(books, funds, a, b)
    require(not fixed or all(v["funding"]["schedule_complete"] for v in doc["assets"].values()),
            "incomplete export schedule")
    report = target / "report.json"
    hp.save(report, doc)
    print("WINDOW", a, b, len(doc["premium_differences"]), "pairs", flush=True)
    return dict(start=a, end=b, sha256=sha256(report))


def build(root, names, start, end, prices, funds, pin, online=False, fixed=True):
    require(names and len(set(names)) == len(names) and set(names) <= set(RESEARCH_SYMBOLS),
            "unknown or duplicate selection")
    require(hp.START <= start <= end <= hp.END, "outside 2021-2025")
    names = [s for s in RESEARCH_SYMBOLS if s in names]
    calendar = months(start, end)
    refs = baseline(prices, funds, pin, names)
    root.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="run.", dir=root))
    print("Run", out, flush=True)
    assets, sources = {}, {}
    for s in names:
        rows = assets[s] = {}
        for i, m in enumerate(calendar, 1):
            inputs = sources[s, m] = {}
            try:
                for k in KINDS:
                    inputs[k] = source(root / "cache", refs, s, k, m, online)
                k = "archive audit"
                rows[m] = r = inspect(inputs, m)
            except Exception as exc:
                raise ValueError(f"{s} {m} {k}: {exc}") from exc
            if not r["prices_ok"] or not r["funding"]["fixed_8h"]:
                print("HOLD", s, m, "paired", r["paired"], "fixed8h", r["funding"]["fixed_8h"],
                      r["errors"], flush=True)
            if i % 12 == 0 or i == len(calendar):
                print(s, i, "/", len(calendar), flush=True)
        print(s, "complete price months", sum(r["prices_ok"] for r in rows.values()),
              "funding events", sum(r["funding"]["events"] for r in rows.values()),
              "missing marks", sum(r["funding"]["missing_marks"] for r in rows.values()))
    series = [(s,) for s in names] + list(combinations(sorted(names), 2))
    eligible = {"-".join(key): {
        mode: [[g[0], g[-1]] for g in periods(assets, key, calendar, flag)]
        for mode, flag in (("prices", False), ("fixed_8h", True))} for key in series}
    groups = periods(assets, names, calendar, fixed)
    windows = [export(out, sources, names, g, fixed) for g in groups]
    doc = dict(schema="dirac-universe-v1", symbols=names, start=start, end=end,
               baseline_sha256=pin if refs else None, assets=assets, eligible=eligible,
               fixed_8h_required=fixed, windows=windows, execution_authorized=False,
               trade_recommendations=False, portfolio_pnl=False)
    hp.save(out / "report.json", doc)
    print(len(names), "assets", len(series)-len(names), "pairs", len(windows), "joint windows")
    print(sha256(out / "report.json"), out / "report.json", flush=True)
    return out, bool(windows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    data = Path.home() / "dirac-data"
    p.add_argument("--root", type=Path, default=data / "batch08g")
    p.add_argument("--prices", type=Path)
    p.add_argument("--funds", type=Path)
    p.add_argument("--pin")
    p.add_argument("--symbols", nargs="+", default=RESEARCH_SYMBOLS)
    p.add_argument("--start", default=hp.START)
    p.add_argument("--end", default=hp.END)
    p.add_argument("--price-only", action="store_true")
    p.add_argument("--download", action="store_true")
    p.add_argument("--replay", action="store_true")
    a = p.parse_args()
    args = (a.root, a.symbols, a.start, a.end, a.prices, a.funds, a.pin)
    try:
        first, ready = build(*args, a.download, not a.price_only)
        if a.replay:
            second, _ = build(*args, False, not a.price_only)
            require((first / "report.json").read_bytes() == (second / "report.json").read_bytes(),
                    "offline replay mismatch")
            print("PASS identical coverage report and window hashes")
        if not ready:
            p.exit(3, "HOLD - no joint window. See eligible in report.json.\n")
        print("Verified run", first)
    except (OSError, ValueError, TypeError, KeyError, BadZipFile, HTTPException,
            CompressionError, csv.Error, RuntimeError) as exc:
        p.exit(1, f"STOP - {exc}. No further requests. Cache retained.\n")


if __name__ == "__main__":
    main()
