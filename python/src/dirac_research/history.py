"""Validated historical candles for research, not execution."""

from __future__ import annotations

import csv
import hashlib
import io
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path


INTERVAL_MS = {
    "1m": 60_000,
    "1h": 3_600_000,
    "1d": 86_400_000,
}

SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
RESEARCH_SYMBOLS = SYMBOLS + ("ADAUSDT", "XRPUSDT", "LINKUSDT")

HEADER = [
    "market",
    "symbol",
    "open_time_ms",
    "available_at_ms",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "trades",
]


def month_bounds(month: str) -> tuple[int, int]:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}", month):
        raise ValueError("month must use YYYY-MM")

    start = datetime.strptime(month, "%Y-%m").replace(
        tzinfo=timezone.utc
    )

    if start.month == 12:
        following = start.replace(year=start.year + 1, month=1)
    else:
        following = start.replace(month=start.month + 1)

    return (
        int(start.timestamp() * 1000),
        int(following.timestamp() * 1000),
    )


def months(start: str, end: str) -> list[str]:
    month_bounds(start)
    month_bounds(end)

    if start > end:
        raise ValueError("start month exceeds end month")

    result = []
    current = start

    while current <= end:
        result.append(current)
        _, next_ms = month_bounds(current)
        current = datetime.fromtimestamp(
            next_ms / 1000,
            timezone.utc,
        ).strftime("%Y-%m")

    return result


def sha256(path: Path) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)

    return digest.hexdigest()


def number(text: str) -> Decimal:
    if len(text) > 80:
        raise ValueError("numeric field too long")

    try:
        value = Decimal(text)
    except InvalidOperation as error:
        raise ValueError("invalid decimal") from error

    if (
        not value.is_finite()
        or value < 0
        or (value and abs(value.adjusted()) > 30)
    ):
        raise ValueError("invalid nonnegative decimal")

    return value


@dataclass(frozen=True)
class Candle:
    market: str
    symbol: str
    open_time_ms: int
    available_at_ms: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    trades: int

    def validate(self, interval: str) -> None:
        step = INTERVAL_MS[interval]

        if (
            self.market not in ("spot", "perpetual")
            or self.symbol not in RESEARCH_SYMBOLS
        ):
            raise ValueError("unsupported candle identity")

        if (
            self.open_time_ms < 0
            or self.open_time_ms % step
            or self.available_at_ms != self.open_time_ms + step
        ):
            raise ValueError("invalid candle timing")

        values = (
            self.open,
            self.high,
            self.low,
            self.close,
            self.volume,
        )

        if any(
            not value.is_finite() or value < 0
            for value in values
        ):
            raise ValueError("invalid candle values")

        if (
            self.low <= 0
            or self.low > min(self.open, self.close)
            or self.high < max(self.open, self.close)
            or self.low > self.high
        ):
            raise ValueError("inconsistent candle prices")

        if self.trades < 0:
            raise ValueError("negative trade count")

    def row(self) -> list[str]:
        return [
            self.market,
            self.symbol,
            str(self.open_time_ms),
            str(self.available_at_ms),
            *[
                str(value)
                for value in (
                    self.open,
                    self.high,
                    self.low,
                    self.close,
                    self.volume,
                )
            ],
            str(self.trades),
        ]


# Observed spot close times in milliseconds, ordered BTC, ETH, SOL.
# Only these exact rows can be excluded. Their prices never enter a CSV.
_OFF_GRID = {
    1613012400000: (1613014854773, 1613014855829, 1613014857968),
    1619323200000: (1619323258146, 1619323259271, 1619323261539),
    1628816400000: (1628819999000, 1628819999000, 1628819999000),
    1640318400000: (1640321994362, 1640321996158, 1640322000475),
    1679659200000: (1679661581646, 1679661583061, 1679661586948),
}


class OffGridClose(ValueError):
    """Unexpected candle close time."""


def archive_candles(path: Path, entry: dict, *, quarantine=None):
    rejected = []
    start, end = month_bounds(entry["month"])
    interval = entry["interval"]

    expected_unit = (
        "us"
        if entry["market"] == "spot"
        and entry["month"] >= "2025-01"
        else "ms"
    )

    if entry["timestamp_unit"] != expected_unit:
        raise ValueError("unexpected archive timestamp unit")

    divisor = 1000 if expected_unit == "us" else 1
    previous = None
    count = 0

    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()

        if (
            len(members) != 1
            or not members[0].filename.endswith(".csv")
            or members[0].file_size > 1024**3
        ):
            raise ValueError("expected one bounded CSV member")

        with archive.open(members[0]) as raw:
            stream = io.TextIOWrapper(
                raw,
                encoding="utf-8-sig",
                newline="",
            )

            for line, fields in enumerate(csv.reader(stream), 1):
                if (
                    line == 1
                    and fields
                    and fields[0] == "open_time"
                ):
                    continue

                if len(fields) != 12:
                    raise ValueError(
                        f"archive row {line}: expected twelve columns"
                    )

                raw_open = int(fields[0])
                raw_close = int(fields[6])

                if raw_open % divisor:
                    raise ValueError(
                        "opening timestamp loses precision"
                    )

                opened = raw_open // divisor
                closed = raw_close // divisor

                candle = Candle(
                    entry["market"],
                    entry["symbol"],
                    opened,
                    opened + INTERVAL_MS[interval],
                    *[number(value) for value in fields[1:6]],
                    int(fields[8]),
                )

                candle.validate(interval)

                if not start <= opened < end:
                    raise ValueError(f"{path.name} row {line}: outside month {opened}")
                if previous is not None and opened <= previous:
                    raise ValueError("duplicate or unordered archive candle")
                previous = opened
                expected = candle.available_at_ms - 1
                if closed != expected:
                    known = _OFF_GRID.get(opened)
                    if (interval != "1h" or entry["market"] != "spot" or not known
                            or candle.symbol not in SYMBOLS
                            or known[SYMBOLS.index(candle.symbol)] != closed
                            or (quarantine is None and "quarantined" not in entry)):
                        raise OffGridClose(f"{path.name} row {line}: open={opened}, "
                                         f"close={closed}, expected={expected}")
                    rejected.append(dict(line=line, open_ms=opened, close_ms=closed,
                                         expected_ms=expected))
                    continue
                count += 1
                yield candle

    if count == 0:
        raise ValueError("empty archive")
    if quarantine is not None:
        quarantine.extend(rejected)
    elif rejected != entry.get("quarantined", []):
        raise ValueError("quarantine differs from archive")


def read_candles(path: Path, market: str, interval: str):
    previous = None
    symbol = None

    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream)

        if next(reader, None) != HEADER:
            raise ValueError("unexpected normalized candle header")

        for fields in reader:
            if len(fields) != len(HEADER):
                raise ValueError("incorrect normalized field count")

            candle = Candle(
                fields[0],
                fields[1],
                int(fields[2]),
                int(fields[3]),
                *[number(value) for value in fields[4:9]],
                int(fields[9]),
            )

            candle.validate(interval)

            if symbol is not None and candle.symbol != symbol:
                raise ValueError(
                    "mixed symbols in normalized file"
                )

            symbol = candle.symbol

            if (
                candle.market != market
                or (
                    previous is not None
                    and candle.open_time_ms <= previous
                )
            ):
                raise ValueError(
                    "wrong market or unordered normalized candles"
                )

            previous = candle.open_time_ms
            yield candle
