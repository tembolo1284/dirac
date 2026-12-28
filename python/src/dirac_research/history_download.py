"""Download checksum-verified monthly public candle archives."""

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from .history import INTERVAL_MS, RESEARCH_SYMBOLS, months, sha256


BASE = "https://data.binance.vision/data"


def fetch(url: str, target: Path, limit: int) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".part")

    try:
        total = 0
        request = Request(
            url,
            headers={"User-Agent": "dirac-history/0.1"},
        )

        with (
            urlopen(request, timeout=60) as response,
            temporary.open("wb") as output,
        ):
            while block := response.read(1024 * 1024):
                total += len(block)

                if total > limit:
                    raise ValueError(
                        "download exceeds configured size limit"
                    )

                output.write(block)

        temporary.replace(target)

    finally:
        temporary.unlink(missing_ok=True)


def download(
    symbol: str,
    interval: str,
    start: str,
    end: str,
    root: Path,
) -> None:
    selected = months(start, end)

    if end >= datetime.now(timezone.utc).strftime("%Y-%m"):
        raise ValueError("request completed months only")

    entries = []

    for market, prefix in (
        ("spot", "spot"),
        ("perpetual", "futures/um"),
    ):
        for month in selected:
            name = f"{symbol}-{interval}-{month}.zip"
            relative = Path("archives") / market / name
            path = root / relative

            url = (
                f"{BASE}/{prefix}/monthly/klines/"
                f"{symbol}/{interval}/{name}"
            )

            checksum = path.with_name(name + ".CHECKSUM")
            fetch(url + ".CHECKSUM", checksum, 16_384)

            fields = checksum.read_text(
                encoding="ascii"
            ).split()

            if (
                len(fields) != 2
                or not re.fullmatch(
                    r"[0-9a-fA-F]{64}",
                    fields[0],
                )
                or fields[1].lstrip("*") != name
            ):
                raise ValueError("invalid checksum document")

            expected = fields[0].lower()

            if not path.exists():
                fetch(url, path, 512 * 1024**2)

            actual = sha256(path)

            if actual != expected:
                raise ValueError(
                    f"checksum mismatch: {path}; "
                    "use a fresh output directory"
                )

            entries.append(
                {
                    "market": market,
                    "symbol": symbol,
                    "interval": interval,
                    "month": month,
                    "timestamp_unit": (
                        "us"
                        if market == "spot"
                        and month >= "2025-01"
                        else "ms"
                    ),
                    "path": relative.as_posix(),
                    "sha256": actual,
                    "url": url,
                }
            )

            print(
                f"verified {market} {month}",
                flush=True,
            )

    manifest = {
        "schema": "dirac-binance-klines-v1",
        "symbol": symbol,
        "quote_asset": "USDT",
        "interval": interval,
        "start": start,
        "end": end,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "entries": entries,
    }

    temporary = root / "manifest.json.part"
    temporary.write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(root / "manifest.json")

    print(root / "manifest.json")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--symbol",
        choices=RESEARCH_SYMBOLS,
        default="BTCUSDT",
    )
    parser.add_argument(
        "--interval",
        choices=INTERVAL_MS,
        default="1h",
    )
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
    )
    args = parser.parse_args()

    try:
        download(
            args.symbol,
            args.interval,
            args.start,
            args.end,
            args.output,
        )
    except (OSError, ValueError) as error:
        parser.exit(
            1,
            f"history download failed: {error}\n",
        )


if __name__ == "__main__":
    main()
