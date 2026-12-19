"""Causal descriptive premium study; no trade orders."""

import argparse
import csv
import json
from collections import deque
from datetime import datetime, timezone
from decimal import Decimal, localcontext
from pathlib import Path

from .history import INTERVAL_MS, read_candles


def rolling_features(history, current, lookback):
    if len(history) < lookback:
        return None, None, None

    with localcontext() as context:
        context.prec = 50

        mean = sum(history, Decimal(0)) / len(history)

        variance = sum(
            ((value - mean) ** 2 for value in history),
            Decimal(0),
        ) / len(history)

        deviation = variance.sqrt()

        zscore = (
            (current - mean) / deviation
            if deviation
            else None
        )

        return mean, deviation, zscore


def study(
    spot_path: Path,
    perpetual_path: Path,
    output: Path,
    interval="1h",
    lookback=24,
    threshold=Decimal("2"),
    split_ms=None,
) -> dict:
    if (
        lookback < 2
        or not threshold.is_finite()
        or threshold <= 0
    ):
        raise ValueError(
            "lookback must be at least two and threshold positive"
        )

    step = INTERVAL_MS[interval]

    spot_rows = iter(
        read_candles(spot_path, "spot", interval)
    )
    perp_rows = iter(
        read_candles(perpetual_path, "perpetual", interval)
    )

    spot = next(spot_rows, None)
    perp = next(perp_rows, None)

    history = deque(maxlen=lookback)
    previous = None

    unmatched_spot = 0
    unmatched_perp = 0
    gap_slots = 0
    groups = {}

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".part")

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

            writer.writerow(
                [
                    "available_at_ms",
                    "symbol",
                    "phase",
                    "spot_close",
                    "perpetual_close",
                    "premium_bps",
                    "prior_mean_bps",
                    "prior_std_bps",
                    "zscore",
                    "status",
                ]
            )

            while spot is not None or perp is not None:
                if perp is None or (
                    spot is not None
                    and spot.open_time_ms < perp.open_time_ms
                ):
                    unmatched_spot += 1
                    spot = next(spot_rows, None)
                    continue

                if spot is None or (
                    perp.open_time_ms < spot.open_time_ms
                ):
                    unmatched_perp += 1
                    perp = next(perp_rows, None)
                    continue

                if (
                    spot.symbol != perp.symbol
                    or spot.available_at_ms
                    != perp.available_at_ms
                ):
                    raise ValueError(
                        "incompatible paired candles"
                    )

                if (
                    previous is not None
                    and spot.open_time_ms != previous + step
                ):
                    gap_slots += (
                        spot.open_time_ms - previous
                    ) // step - 1

                    history.clear()

                previous = spot.open_time_ms

                with localcontext() as context:
                    context.prec = 50

                    premium = (
                        perp.close / spot.close - 1
                    ) * 10_000

                    mean, deviation, zscore = rolling_features(
                        history,
                        premium,
                        lookback,
                    )

                    status = (
                        "watch"
                        if zscore is not None
                        and abs(zscore) >= threshold
                        else "observe"
                    )

                    if split_ms is None:
                        phase = "research"
                    else:
                        phase = (
                            "train"
                            if spot.available_at_ms < split_ms
                            else "test"
                        )

                    group = groups.setdefault(
                        phase,
                        {
                            "rows": 0,
                            "sum": Decimal(0),
                            "min": premium,
                            "max": premium,
                            "watch_rows": 0,
                        },
                    )

                    group["rows"] += 1
                    group["sum"] += premium
                    group["min"] = min(group["min"], premium)
                    group["max"] = max(group["max"], premium)
                    group["watch_rows"] += int(status == "watch")

                    writer.writerow(
                        [
                            spot.available_at_ms,
                            spot.symbol,
                            phase,
                            spot.close,
                            perp.close,
                            premium,
                            "" if mean is None else mean,
                            "" if deviation is None else deviation,
                            "" if zscore is None else zscore,
                            status,
                        ]
                    )

                history.append(premium)
                spot = next(spot_rows, None)
                perp = next(perp_rows, None)

        if not groups:
            raise ValueError("no matching candles")

        summaries = {
            name: {
                "rows": group["rows"],
                "mean_premium_bps": str(
                    group["sum"] / group["rows"]
                ),
                "min_premium_bps": str(group["min"]),
                "max_premium_bps": str(group["max"]),
                "watch_rows": group["watch_rows"],
            }
            for name, group in groups.items()
        }

        report = {
            "mode": "descriptive_perpetual_premium_only",
            "quote_asset": "USDT",
            "interval": interval,
            "lookback": lookback,
            "z_threshold": str(threshold),
            "unmatched_spot_rows": unmatched_spot,
            "unmatched_perpetual_rows": unmatched_perp,
            "matched_gap_slots": gap_slots,
            "groups": summaries,
            "funding_included": False,
            "execution_model_included": False,
            "trade_recommendations": False,
        }

        temporary.replace(output)

        output.with_suffix(
            output.suffix + ".summary.json"
        ).write_text(
            json.dumps(report, indent=2) + "\n",
            encoding="utf-8",
        )

        return report

    finally:
        temporary.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument(
        "--spot",
        type=Path,
        required=True,
    )
    parser.add_argument(
        "--perpetual",
        type=Path,
        required=True,
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
    )
    parser.add_argument(
        "--interval",
        choices=INTERVAL_MS,
        default="1h",
    )
    parser.add_argument(
        "--lookback",
        type=int,
        default=24,
    )
    parser.add_argument(
        "--z-threshold",
        type=Decimal,
        default=Decimal("2"),
    )
    parser.add_argument(
        "--split",
        help="Optional UTC test-start date, YYYY-MM-DD",
    )

    args = parser.parse_args()

    try:
        split = (
            int(
                datetime.strptime(
                    args.split,
                    "%Y-%m-%d",
                )
                .replace(tzinfo=timezone.utc)
                .timestamp()
                * 1000
            )
            if args.split
            else None
        )

        report = study(
            args.spot,
            args.perpetual,
            args.output,
            args.interval,
            args.lookback,
            args.z_threshold,
            split,
        )

        print(json.dumps(report, indent=2))

    except (OSError, ValueError) as error:
        parser.exit(
            1,
            f"history study failed: {error}\n",
        )


if __name__ == "__main__":
    main()
