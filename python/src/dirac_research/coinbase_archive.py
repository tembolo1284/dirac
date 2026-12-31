"""Raw Coinbase Exchange pages for weekly v2. No signal or return calculation."""
import argparse
import json
import os
import sys
import time
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from http.client import HTTPSConnection, HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory

from . import weekly_protocol as w
from .funding_panel import require

PLAN = "a9aaccc639e2fa76ef8480cbf1656be529cfa3fca3dd4c03407cadc5424b635a"
HOST = "api.exchange.coinbase.com"
LIMIT = 1 << 20


def windows():
    plan = (w.ROOT / "coinbase-weekly-v2.json").read_bytes()
    require(sha256(plan).hexdigest() == PLAN and plan == w.encoded(), "protocol changed")
    hours = w.hours(w.calendar("history"))
    stop, step = hours[-1] + w.H, 240 * w.H
    return [(a, min(a + step, stop)) for a in range(hours[0], stop, step)]


def query(a, b):
    def utc(ms):
        return datetime.fromtimestamp(ms // 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return f"/products/BTC-USD/candles?granularity=3600&start={utc(a)}&end={utc(b)}"


def download(path):
    for n in range(5):
        time.sleep(0.35 if n == 0 else 2**n)
        conn = HTTPSConnection(HOST, timeout=30)
        try:
            conn.request("GET", path, headers={"User-Agent": "DiracResearch/2A",
                                              "Accept": "application/json"})
            r = conn.getresponse()
            if r.status == 429 or 500 <= r.status < 600:
                raise OSError(f"HTTP {r.status}")
            require(r.status == 200, f"HTTP {r.status} for {path}")
            size = r.length
            body = r.read(LIMIT + 1)
            require(len(body) <= LIMIT, "oversized response")
            if size is not None and len(body) != size:
                raise OSError("short response")
            return body
        except (OSError, HTTPException) as exc:
            if n == 4:
                raise
            print("Retry", n + 1, path, exc, file=sys.stderr)
        finally:
            conn.close()


def encode(obj):
    return (json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def describe(a, b, raw, stamp):
    require(type(stamp) is int and stamp > 0 and len(raw) <= LIMIT, "bad page")
    rows = json.loads(raw.decode("utf-8"), parse_float=Decimal)
    require(isinstance(rows, list) and len(rows) <= 300, "bad candle response")
    for row in rows:
        require(isinstance(row, list) and len(row) == 6 and type(row[0]) is int
                and all(type(x) is int or isinstance(x, Decimal) and x.is_finite()
                        for x in row[1:]), f"bad candle format at {a}")
    return dict(start_ms=a, end_exclusive_ms=b, url="https://" + HOST + query(a, b),
                fetched_ns=stamp, bytes=len(raw), rows=len(rows), sha256=sha256(raw).hexdigest())


def archive(root, fetch=False):
    spans = windows()
    seal = root / "inventory.json"
    sealed = seal.exists()
    require(fetch or sealed, "offline replay needs a sealed inventory")
    if fetch:
        root.mkdir(parents=True, exist_ok=True)
    pages = []
    for i, (a, b) in enumerate(spans, 1):
        dest = root / str(a)
        if not dest.exists():
            require(fetch and not sealed, f"missing page {a}")
            print(f"Fetching {i}/{len(spans)}", query(a, b), file=sys.stderr)
            raw = download(query(a, b))
            meta = describe(a, b, raw, time.time_ns())
            with TemporaryDirectory(dir=root) as tmp:
                stage = Path(tmp) / "page"
                stage.mkdir()
                (stage / "body.json").write_bytes(raw)
                (stage / "meta.json").write_bytes(encode(meta))
                stage.rename(dest)
        saved = (dest / "meta.json").read_bytes()
        row = describe(a, b, (dest / "body.json").read_bytes(), json.loads(saved)["fetched_ns"])
        require(saved == encode(row), f"changed page {a}")
        pages.append(row)
    data = encode(dict(schema="dirac.coinbase-raw.v1", plan_sha256=PLAN, pages=pages,
                       strategy_evaluated=False, execution_authorized=False))
    if not sealed:
        with TemporaryDirectory(dir=root) as tmp:
            src = Path(tmp) / "index"
            src.write_bytes(data)
            os.link(src, seal)
    require(seal.read_bytes() == data, "changed inventory")
    print("Pages", len(pages), "empty", sum(p["rows"] == 0 for p in pages),
          "inventory SHA256", sha256(data).hexdigest(), file=sys.stderr)
    return data


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("root", type=Path)
    cli.add_argument("--fetch", action="store_true")
    args = cli.parse_args()
    sys.stdout.buffer.write(archive(args.root, args.fetch))
