"""Download checksum-verified monthly funding-rate archives."""

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from .history import RESEARCH_SYMBOLS, months, sha256
from .history_download import fetch


def download_funding(
    symbol: str,
    start: str,
    end: str,
    output: Path,
) -> dict:
    selected = months(start, end)

    if (
        symbol not in RESEARCH_SYMBOLS
        or end >= datetime.now(timezone.utc).strftime("%Y-%m")
    ):
        raise ValueError(
            "use a supported symbol and completed months"
        )

    entries = []

    for month in selected:
        name = f"{symbol}-fundingRate-{month}.zip"
        relative = Path("archives") / name
        path = output / relative

        url = (
            "https://data.binance.vision/data/"
            "futures/um/monthly/fundingRate/"
            f"{symbol}/{name}"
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
            raise ValueError(
                "invalid funding checksum document"
            )

        if not path.exists():
            fetch(url, path, 64 * 1024**2)

        actual = sha256(path)

        if actual != fields[0].lower():
            raise ValueError(
                "funding checksum mismatch; "
                "use a fresh directory"
            )

        entries.append(
            {
                "symbol": symbol,
                "month": month,
                "timestamp_unit": "ms",
                "path": relative.as_posix(),
                "url": url,
                "sha256": actual,
            }
        )

        print(
            f"verified funding {symbol} {month}",
            flush=True,
        )

    manifest = {
        "schema": "dirac-binance-funding-v1",
        "symbol": symbol,
        "quote_asset": "USDT",
        "product": "linear-perpetual",
        "start": start,
        "end": end,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "entries": entries,
    }

    temporary = output / "funding-manifest.json.part"

    temporary.write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )

    temporary.replace(output / "funding-manifest.json")

    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument(
        "--symbol",
        choices=RESEARCH_SYMBOLS,
        default="BTCUSDT",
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
        download_funding(
            args.symbol,
            args.start,
            args.end,
            args.output,
        )
        print(args.output / "funding-manifest.json")

    except (OSError, ValueError) as error:
        parser.exit(
            1,
            f"funding download failed: {error}\n",
        )


if __name__ == "__main__":
    main()
