"""Normalize funding archives and report observed coverage."""

import argparse
import csv
import json
from decimal import Decimal
from pathlib import Path

from .funding import HEADER, archive_events
from .history import months, sha256


INTERVAL_TOLERANCE_MS = 5_000


def normalize_funding(
    manifest_path: Path,
    output: Path,
) -> dict:
    manifest = json.loads(
        manifest_path.read_text(encoding="utf-8")
    )

    if (
        manifest["schema"] != "dirac-binance-funding-v1"
        or manifest["quote_asset"] != "USDT"
        or manifest["product"] != "linear-perpetual"
    ):
        raise ValueError("unsupported funding manifest")

    root = manifest_path.resolve().parent

    entries = sorted(
        manifest["entries"],
        key=lambda entry: entry["month"],
    )

    if [
        entry["month"] for entry in entries
    ] != months(manifest["start"], manifest["end"]):
        raise ValueError(
            "missing or duplicated funding months"
        )

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".part")

    count = 0
    discontinuities = 0
    positive = 0
    negative = 0
    nonexact_intervals = 0
    max_deviation_ms = 0
    rate_sum = Decimal(0)

    first = None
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
                if entry["symbol"] != manifest["symbol"]:
                    raise ValueError(
                        "funding symbol mismatch"
                    )

                relative = Path(entry["path"])
                path = (root / relative).resolve()

                if (
                    relative.is_absolute()
                    or not path.is_relative_to(root)
                ):
                    raise ValueError(
                        "funding path escapes manifest directory"
                    )

                if sha256(path) != entry["sha256"]:
                    raise ValueError(
                        "funding archive checksum mismatch"
                    )

                for event in archive_events(path, entry):
                    if previous is not None:
                        if event.funding_time_ms <= previous:
                            raise ValueError(
                                "overlapping funding archives"
                            )

                        deviation_ms = abs(
                            event.funding_time_ms
                            - previous
                            - event.interval_hours * 3_600_000
                        )

                        nonexact_intervals += int(
                            deviation_ms != 0
                        )
                        max_deviation_ms = max(
                            max_deviation_ms,
                            deviation_ms,
                        )
                        discontinuities += int(
                            deviation_ms
                            > INTERVAL_TOLERANCE_MS
                        )

                    if first is None:
                        first = event.funding_time_ms

                    previous = event.funding_time_ms
                    positive += int(event.funding_rate > 0)
                    negative += int(event.funding_rate < 0)
                    rate_sum += event.funding_rate

                    writer.writerow(event.row())
                    count += 1

        report = {
            "symbol": manifest["symbol"],
            "quote_asset": "USDT",
            "events": count,
            "first_time_ms": first,
            "last_time_ms": previous,
            "positive_events": positive,
            "negative_events": negative,
            "sum_observed_rates_bps": str(
                rate_sum * 10_000
            ),
            "interval_tolerance_ms": INTERVAL_TOLERANCE_MS,
            "nonexact_intervals": nonexact_intervals,
            "max_interval_deviation_ms": max_deviation_ms,
            "interval_discontinuities": discontinuities,
            "events_with_payment_mark": 0,
            "cash_pnl_available": False,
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
        "--output",
        type=Path,
        required=True,
    )

    args = parser.parse_args()

    try:
        report = normalize_funding(
            args.manifest,
            args.output,
        )
        print(json.dumps(report, indent=2))

    except (OSError, ValueError, KeyError) as error:
        parser.exit(
            1,
            f"funding normalization failed: {error}\n",
        )


if __name__ == "__main__":
    main()
