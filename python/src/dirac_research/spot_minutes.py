"""Checked minute observations for the frozen long spot windows."""
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from collections import defaultdict
from datetime import datetime, timezone
from time import sleep

from .funding_panel import require
from .history import RESEARCH_SYMBOLS, archive_candles, sha256
from .history_download import BASE, fetch
from .history_panel import verify
from .spot_paths import HOUR

MINUTE = HOUR//60


def reconcile(hour, candles):
    key = (hour.symbol, hour.open_time_ms)
    require(len(candles) == 60 and hour.market == "spot", f"missing minutes {key}")
    for i, c in enumerate(candles):
        c.validate("1m")
        require(c.market == "spot" and c.symbol == hour.symbol
                and c.open_time_ms == key[1]+i*MINUTE, f"minute identity {key} {i}")
    actual = candles[0].open, max(c.high for c in candles), min(c.low for c in candles), candles[-1].close
    expected = hour.open, hour.high, hour.low, hour.close
    require(actual == expected, f"OHLC mismatch {key} {actual} vs {expected}")


def obtain(cache, name, url, online, *, limit=64*1024**2):
    folder = cache/name[:-4]
    if not folder.exists():
        require(online, f"missing offline archive {name}")
        for i in range(3):
            try:
                with TemporaryDirectory(dir=cache) as temp:
                    pair = Path(temp)/"pair"
                    pair.mkdir()
                    sleep(0.15)
                    fetch(url+".CHECKSUM", pair/(name+".CHECKSUM"), 16384)
                    fetch(url, pair/name, limit)
                    verify(pair, name)
                    pair.rename(folder)
                break
            except (OSError, HTTPException):
                if i == 2:
                    raise
                sleep(2**i)
    return folder/name, dict(url=url, sha256=verify(folder, name),
                             checksum_sha256=sha256(folder/(name+".CHECKSUM")))


def load(cache, books, wanted, online):
    months, bars, manifest = defaultdict(set), defaultdict(list), {}
    for symbol, t in wanted:
        require(symbol in RESEARCH_SYMBOLS and t % HOUR == 0, "window identity")
        month = datetime.fromtimestamp(t//1000, timezone.utc).strftime("%Y-%m")
        months[symbol, month].add(t)
    for i, ((symbol, month), times) in enumerate(sorted(months.items()), 1):
        name = f"{symbol}-1m-{month}.zip"
        url = f"{BASE}/spot/monthly/klines/{symbol}/1m/{name}"
        if online:
            print(i, "/", len(months), name, flush=True)
        path, manifest[name] = obtain(cache, name, url, online)
        spec = dict(market="spot", symbol=symbol, interval="1m", month=month,
                    timestamp_unit="us" if month >= "2025-01" else "ms")
        for c in archive_candles(path, spec):
            t = c.open_time_ms//HOUR*HOUR
            if t in times:
                bars[symbol, t].append(c)
        for t in sorted(times):
            reconcile(books[symbol][t], bars[symbol, t])
    return bars, manifest
