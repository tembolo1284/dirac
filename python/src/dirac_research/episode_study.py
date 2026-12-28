"""Group premium flags and attach ex-post observed funding."""

import argparse
import csv
import json
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from decimal import Decimal, localcontext
from pathlib import Path

from .funding import decimal_value, read_funding
from .history import INTERVAL_MS, RESEARCH_SYMBOLS, sha256


OUTPUT_HEADER = [
    "episode",
    "symbol",
    "phase",
    "direction",
    "state",
    "start_ms",
    "last_watch_ms",
    "end_ms",
    "watch_bars",
    "entry_premium_bps",
    "exit_premium_bps",
    "premium_change_bps",
    "observed_funding_events",
    "observed_funding_rate_sum_bps",
    "missing_payment_marks",
    "unit_short_funding_amount",
]


@dataclass(frozen=True)
class Observation:
    time_ms: int
    symbol: str
    phase: str
    premium: Decimal
    zscore: Decimal | None
    status: str

    def direction(self) -> str:
        if self.zscore is None or self.zscore == 0:
            raise ValueError(
                "watch observation requires a nonzero z-score"
            )

        return (
            "high-relative-premium"
            if self.zscore > 0
            else "low-relative-premium"
        )


def observations(path: Path, step: int):
    previous = None
    symbol = None

    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)

        required = {
            "available_at_ms",
            "symbol",
            "phase",
            "premium_bps",
            "zscore",
            "status",
        }

        if (
            reader.fieldnames is None
            or not required.issubset(reader.fieldnames)
        ):
            raise ValueError(
                "missing premium study columns"
            )

        for row in reader:
            point = Observation(
                int(row["available_at_ms"]),
                row["symbol"],
                row["phase"],
                decimal_value(row["premium_bps"]),
                (
                    None
                    if row["zscore"] == ""
                    else decimal_value(row["zscore"])
                ),
                row["status"],
            )

            if (
                point.time_ms < 0
                or point.time_ms % step
                or point.symbol not in RESEARCH_SYMBOLS
                or point.phase not in (
                    "research",
                    "train",
                    "test",
                )
                or point.status not in ("watch", "observe")
            ):
                raise ValueError(
                    "invalid premium observation"
                )

            if (
                previous is not None
                and point.time_ms <= previous
            ):
                raise ValueError(
                    "premium observations must increase"
                )

            if (
                symbol is not None
                and point.symbol != symbol
            ):
                raise ValueError("mixed premium symbols")

            if point.status == "watch":
                point.direction()

            previous = point.time_ms
            symbol = point.symbol

            yield point


def grouped(points, step):
    active = None
    previous = None

    for point in points:
        if previous is not None:
            if point.time_ms != previous.time_ms + step:
                reason = "censored_gap"
            elif point.phase != previous.phase:
                reason = "censored_phase"
            else:
                reason = None

            if active is not None and reason is not None:
                yield active, previous.time_ms, None, reason
                active = None

        direction = (
            point.direction()
            if point.status == "watch"
            else None
        )

        if active is not None and (
            direction is None
            or direction != active["direction"]
        ):
            state = (
                "closed"
                if direction is None
                else "direction_change"
            )

            yield active, point.time_ms, point.premium, state
            active = None

        if direction is not None:
            if active is None:
                active = {
                    "symbol": point.symbol,
                    "phase": point.phase,
                    "direction": direction,
                    "start_ms": point.time_ms,
                    "last_watch_ms": point.time_ms,
                    "watch_bars": 1,
                    "entry_premium": point.premium,
                }
            else:
                active["last_watch_ms"] = point.time_ms
                active["watch_bars"] += 1

        previous = point

    if active is not None:
        yield active, previous.time_ms, None, "censored_end"


def study_episodes(
    premium_path: Path,
    funding_path: Path,
    output: Path,
    interval="1h",
) -> dict:
    events = read_funding(funding_path)
    times = [event.funding_time_ms for event in events]
    step = INTERVAL_MS[interval]

    observed_rows = 0

    def checked_points():
        nonlocal observed_rows

        for point in observations(premium_path, step):
            if point.symbol != events[0].symbol:
                raise ValueError(
                    "premium and funding symbols disagree"
                )

            observed_rows += 1
            yield point

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".part")

    total = 0
    closed = 0
    censored = 0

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
            writer.writerow(OUTPUT_HEADER)

            for (
                episode,
                end_ms,
                exit_premium,
                state,
            ) in grouped(checked_points(), step):
                selected = events[
                    bisect_right(
                        times,
                        episode["start_ms"],
                    ):
                    bisect_left(times, end_ms)
                ]

                missing_marks = sum(
                    event.payment_mark is None
                    for event in selected
                )

                with localcontext() as context:
                    context.prec = 50

                    rate_bps = sum(
                        (
                            event.funding_rate
                            for event in selected
                        ),
                        Decimal(0),
                    ) * 10_000

                    unit_amount = ""

                    if selected and not missing_marks:
                        unit_amount = str(
                            sum(
                                (
                                    event.short_payment(
                                        Decimal(1)
                                    )
                                    for event in selected
                                ),
                                Decimal(0),
                            )
                        )

                    change = (
                        ""
                        if exit_premium is None
                        else str(
                            exit_premium
                            - episode["entry_premium"]
                        )
                    )

                    total += 1
                    closed += int(
                        state in (
                            "closed",
                            "direction_change",
                        )
                    )
                    censored += int(
                        state.startswith("censored_")
                    )

                    writer.writerow(
                        [
                            total,
                            episode["symbol"],
                            episode["phase"],
                            episode["direction"],
                            state,
                            episode["start_ms"],
                            episode["last_watch_ms"],
                            end_ms,
                            episode["watch_bars"],
                            episode["entry_premium"],
                            (
                                ""
                                if exit_premium is None
                                else exit_premium
                            ),
                            change,
                            len(selected),
                            rate_bps,
                            missing_marks,
                            unit_amount,
                        ]
                    )

        if observed_rows == 0:
            raise ValueError("empty premium study")

        report = {
            "mode": "ex_post_premium_episodes",
            "observations": observed_rows,
            "interval": interval,
            "episodes": total,
            "closed_episodes": closed,
            "censored_episodes": censored,
            "premium_sha256": sha256(premium_path),
            "funding_sha256": sha256(funding_path),
            "funding_first_time_ms": (
                events[0].funding_time_ms
            ),
            "funding_last_time_ms": (
                events[-1].funding_time_ms
            ),
            "funding_window": (
                "start < funding_time < end"
            ),
            "funding_coverage_guaranteed": False,
            "cash_pnl_available": False,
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
        "--premium",
        type=Path,
        required=True,
    )
    parser.add_argument(
        "--funding",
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

    args = parser.parse_args()

    try:
        report = study_episodes(
            args.premium,
            args.funding,
            args.output,
            args.interval,
        )

        print(json.dumps(report, indent=2))

    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
    ) as error:
        parser.exit(
            1,
            f"episode study failed: {error}\n",
        )


if __name__ == "__main__":
    main()
