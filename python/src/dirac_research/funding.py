"""Validated linear-perpetual funding events for offline research."""

import csv
import io
import zipfile
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path

from .history import RESEARCH_SYMBOLS, month_bounds


HEADER = [
    "symbol",
    "funding_time_ms",
    "interval_hours",
    "funding_rate",
    "payment_mark",
]

ARCHIVE_HEADER = [
    "calc_time",
    "funding_interval_hours",
    "last_funding_rate",
]


def decimal_value(text: str) -> Decimal:
    if len(text) > 80:
        raise ValueError("funding decimal is too long")

    try:
        value = Decimal(text)
    except InvalidOperation as error:
        raise ValueError("invalid funding decimal") from error

    if (
        not value.is_finite()
        or (value and abs(value.adjusted()) > 30)
    ):
        raise ValueError("nonfinite or excessive funding decimal")

    return value


@dataclass(frozen=True)
class FundingEvent:
    symbol: str
    funding_time_ms: int
    interval_hours: int
    funding_rate: Decimal
    payment_mark: Decimal | None = None

    def validate(self) -> None:
        if (
            self.symbol not in RESEARCH_SYMBOLS
            or self.funding_time_ms < 0
            or self.interval_hours <= 0
        ):
            raise ValueError(
                "invalid funding event identity or time"
            )

        if not self.funding_rate.is_finite():
            raise ValueError("nonfinite funding rate")

        if self.payment_mark is not None and (
            not self.payment_mark.is_finite()
            or self.payment_mark <= 0
        ):
            raise ValueError("invalid payment mark")

    def row(self) -> list:
        return [
            self.symbol,
            self.funding_time_ms,
            self.interval_hours,
            str(self.funding_rate),
            (
                ""
                if self.payment_mark is None
                else str(self.payment_mark)
            ),
        ]

    def short_payment(
        self,
        base_quantity: Decimal,
    ) -> Decimal | None:
        """Gross quote-currency funding for a linear short."""
        self.validate()

        if not base_quantity.is_finite() or base_quantity < 0:
            raise ValueError("invalid underlying quantity")

        if self.payment_mark is None:
            return None

        with localcontext() as context:
            context.prec = 50

            return (
                base_quantity
                * self.payment_mark
                * self.funding_rate
            )


def archive_events(path: Path, entry: dict):
    start, end = month_bounds(entry["month"])

    if entry["timestamp_unit"] != "ms":
        raise ValueError(
            "funding archives require millisecond timestamps"
        )

    previous = None
    count = 0

    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()

        if (
            len(members) != 1
            or not members[0].filename.endswith(".csv")
            or members[0].file_size > 64 * 1024**2
        ):
            raise ValueError("expected one bounded funding CSV")

        with archive.open(members[0]) as raw:
            reader = csv.reader(
                io.TextIOWrapper(
                    raw,
                    encoding="utf-8-sig",
                    newline="",
                )
            )

            if next(reader, None) != ARCHIVE_HEADER:
                raise ValueError(
                    "unsupported funding archive header"
                )

            for fields in reader:
                if len(fields) != 3:
                    raise ValueError(
                        "expected three funding archive fields"
                    )

                event = FundingEvent(
                    entry["symbol"],
                    int(fields[0]),
                    int(fields[1]),
                    decimal_value(fields[2]),
                )

                event.validate()

                if (
                    not start <= event.funding_time_ms < end
                    or (
                        previous is not None
                        and event.funding_time_ms <= previous
                    )
                ):
                    raise ValueError(
                        "funding time outside month or not increasing"
                    )

                previous = event.funding_time_ms
                count += 1

                yield event

    if count == 0:
        raise ValueError("empty funding archive")


def read_funding(path: Path) -> list[FundingEvent]:
    result = []
    symbol = None

    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream)

        if next(reader, None) != HEADER:
            raise ValueError(
                "unexpected normalized funding header"
            )

        for fields in reader:
            if len(fields) != 5:
                raise ValueError(
                    "expected five normalized funding fields"
                )

            event = FundingEvent(
                fields[0],
                int(fields[1]),
                int(fields[2]),
                decimal_value(fields[3]),
                (
                    None
                    if fields[4] == ""
                    else decimal_value(fields[4])
                ),
            )

            event.validate()

            if symbol is not None and event.symbol != symbol:
                raise ValueError("mixed funding symbols")

            if (
                result
                and event.funding_time_ms
                <= result[-1].funding_time_ms
            ):
                raise ValueError(
                    "duplicate or unordered funding events"
                )

            symbol = event.symbol
            result.append(event)

    if not result:
        raise ValueError("no funding events")

    return result
