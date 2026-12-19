"""Normalize verified archives without inventing missing bars."""

import argparse
import csv
import json
from pathlib import Path

from .history import (
    HEADER,
    INTERVAL_MS,
    archive_candles,
    month_bounds,
    months,
    sha256,
)


def normalize(
    manifest_path: Path,
    market: str,
    output: Path,
) -> dict:
    root = manifest_path.resolve().parent

    manifest = json.loads(
        manifest_path.read_text(encoding="utf-8")
    )

    if (
        manifest["schema"] != "dirac-binance-klines-v1"
        or manifest["quote_asset"] != "USDT"
    ):
        raise ValueError("unsupported manifest")

    selected = months(
        manifest["start"],
        manifest["end"],
    )

    entries = sorted(
        (
            item
            for item in manifest["entries"]
            if item["market"] == market
        ),
        key=lambda item: item["month"],
    )

    if [entry["month"] for entry in entries] != selected:
        raise ValueError("missing or duplicate archive months")

    step = INTERVAL_MS[manifest["interval"]]
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".part")

    count = 0
    previous = None

    try:
        with temporary.open(
            "w",
            encoding="utf-8",
            newline="",
        ) as stream:
            writer = csv.writer(
                stream,
                lineterminator="\n",
            )
            writer.writerow(HEADER)

            for entry in entries:
                if (
                    entry["symbol"] != manifest["symbol"]
                    or entry["interval"] != manifest["interval"]
                ):
                    raise ValueError(
                        "inconsistent archive identity"
                    )

                relative = Path(entry["path"])
                path = (root / relative).resolve()

                if (
                    relative.is_absolute()
                    or not path.is_relative_to(root)
                ):
                    raise ValueError(
                        "archive path escapes manifest directory"
                    )

                if sha256(path) != entry["sha256"]:
                    raise ValueError(
                        "cached archive checksum mismatch"
                    )

                for candle in archive_candles(path, entry):
                    if (
                        previous is not None
                        and candle.open_time_ms <= previous
                    ):
                        raise ValueError(
                            "overlapping archive rows"
                        )

                    writer.writerow(candle.row())
                    previous = candle.open_time_ms
                    count += 1

        expected = (
            month_bounds(manifest["end"])[1]
            - month_bounds(manifest["start"])[0]
        ) // step

        report = {
            "market": market,
            "symbol": manifest["symbol"],
            "interval": manifest["interval"],
            "rows": count,
            "expected_slots": expected,
            "missing_slots": expected - count,
            "manifest": str(manifest_path.resolve()),
        }

        temporary.replace(output)

        output.with_suffix(
            output.suffix + ".meta.json"
        ).write_text(
            json.dumps(report, indent=2) + "\n",
            encoding="utf-8",
        )

        return report

    finally:
        temporary.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument(
        "--market",
        choices=("spot", "perpetual"),
        required=True,
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
    )
    args = parser.parse_args()

    try:
        result = normalize(
            args.manifest,
            args.market,
            args.output,
        )
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(
            1,
            f"history normalization failed: {error}\n",
        )


if __name__ == "__main__":
    main()
