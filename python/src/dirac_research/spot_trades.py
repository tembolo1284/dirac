"""Reconcile selected UTC minutes to raw daily spot trades in archive order."""
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal as D
from io import BufferedReader
from zipfile import ZipFile

from .funding_panel import require
from .history import Candle, RESEARCH_SYMBOLS
from .history_download import BASE
from .spot_minutes import MINUTE, obtain

DAY = 1440*MINUTE


def scan(lines, day, wanted):
    scale = 1000 if day >= 1735689600000 else 1
    lo, hi = day*scale, (day+DAY)*scale
    width = MINUTE*scale
    picked = {t: [] for t in wanted}
    last = last_id = -1
    for line in lines:
        ident, price, qty, _, raw, flags = line.split(b",", 5)
        stamp = int(raw)
        if not lo <= stamp < hi:
            raise ValueError("trade timestamp outside UTC day")
        t = stamp//width*MINUTE
        if t not in picked:
            continue
        seq = picked[t]
        i, x, q = int(ident), D(price.decode()), D(qty.decode())
        require(x.is_finite() and q.is_finite() and min(x, q) > 0 and i > last_id
                and stamp >= last and (not seq or i == seq[-1][0]+1)
                and flags.strip().lower() in (b"true,true", b"false,true",
                                              b"true,false", b"false,false"), f"bad trade {t} {i}")
        seq.append((i, stamp, x, q))
        last, last_id = stamp, i
    return picked


def reconcile(c, rows):
    require(rows, f"empty trades {c.symbol} {c.open_time_ms}")
    xs = tuple(r[2] for r in rows)
    t = c.open_time_ms
    actual = Candle("spot", c.symbol, t, t+MINUTE, xs[0], max(xs), min(xs), xs[-1],
                    sum(r[3] for r in rows), len(rows))
    require(actual == c, f"trade mismatch {actual} vs {c}")
    return xs


def collect(cache, selected, fetch):
    days, tape, archive, audit = defaultdict(dict), {}, {}, []
    for (sym, t), c in sorted(selected.items()):
        require(sym in RESEARCH_SYMBOLS and (c.symbol, c.open_time_ms) == (sym, t), "identity")
        days[sym, t//DAY*DAY][t] = c
    for k, ((sym, day), candles) in enumerate(sorted(days.items()), 1):
        date = datetime.fromtimestamp(day//1000, timezone.utc).date()
        name = f"{sym}-trades-{date}.zip"
        print(k, "/", len(days), name, flush=True)
        url = f"{BASE}/spot/daily/trades/{sym}/{name}"
        path, archive[name] = obtain(cache, name, url, fetch, limit=1024**3)
        with ZipFile(path) as z:
            item, = z.infolist()
            require(item.filename == name[:-4]+".csv" and item.file_size <= 10*1024**3, name)
            with BufferedReader(z.open(item), 1024**2) as f:
                found = scan(f, day, candles)
        for t, rows in found.items():
            tape[sym, t] = reconcile(candles[t], rows)
            audit.append(dict(series=sym, open_ms=t, trades=len(rows), first_id=rows[0][0],
                              last_id=rows[-1][0], first_time=rows[0][1], last_time=rows[-1][1],
                              unit="us" if date.year >= 2025 else "ms", archive=name))
    return tape, archive, audit
