"""Single-instrument momentum reference implementation.

All prices are integer ticks and quantities are integer lots.
The CSV interface intentionally supports plain, unquoted integer fields.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from typing import Iterable, Iterator, TextIO


I64_MAX = (1 << 63) - 1
U64_MAX = (1 << 64) - 1

INPUT_HEADER = (
    "sequence,timestamp_ns,bid_ticks,ask_ticks,bid_lots,ask_lots"
)
OUTPUT_HEADER = "sequence,timestamp_ns,target_lots,reason"


def require_integer(
    name: str,
    value: int,
    minimum: int,
    maximum: int,
) -> None:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(
            f"{name} must be an integer in [{minimum}, {maximum}]"
        )


@dataclass(frozen=True)
class Quote:
    sequence: int
    timestamp_ns: int
    bid_ticks: int
    ask_ticks: int
    bid_lots: int
    ask_lots: int

    def __post_init__(self) -> None:
        require_integer("sequence", self.sequence, 0, U64_MAX)
        require_integer("timestamp_ns", self.timestamp_ns, 0, U64_MAX)
        require_integer("bid_ticks", self.bid_ticks, 1, I64_MAX)
        require_integer("ask_ticks", self.ask_ticks, 1, I64_MAX)
        require_integer("bid_lots", self.bid_lots, 1, U64_MAX)
        require_integer("ask_lots", self.ask_lots, 1, U64_MAX)

        if self.bid_ticks > self.ask_ticks:
            raise ValueError("bid price exceeds ask price")

    @property
    def midpoint_x2(self) -> int:
        return self.bid_ticks + self.ask_ticks

    @property
    def spread_ticks(self) -> int:
        return self.ask_ticks - self.bid_ticks


@dataclass(frozen=True)
class MomentumConfig:
    threshold_ticks: int = 1
    target_lots: int = 1
    max_spread_ticks: int = 2

    def __post_init__(self) -> None:
        require_integer(
            "threshold_ticks", self.threshold_ticks, 1, I64_MAX
        )
        require_integer("target_lots", self.target_lots, 1, I64_MAX)
        require_integer(
            "max_spread_ticks", self.max_spread_ticks, 0, I64_MAX
        )


@dataclass(frozen=True)
class PositionIntent:
    sequence: int
    timestamp_ns: int
    target_lots: int
    reason: str


class Momentum:
    def __init__(self, config: MomentumConfig | None = None) -> None:
        self.config = config if config is not None else MomentumConfig()
        self._last_accepted: Quote | None = None
        self._reference_midpoint_x2: int | None = None

    def on_quote(self, quote: Quote) -> PositionIntent:
        previous = self._last_accepted

        if previous is not None:
            if quote.sequence <= previous.sequence:
                raise ValueError("quote sequence must increase")

            if quote.timestamp_ns < previous.timestamp_ns:
                raise ValueError("quote timestamp cannot move backward")

        midpoint_x2 = quote.midpoint_x2
        threshold_x2 = self.config.threshold_ticks * 2

        if quote.spread_ticks > self.config.max_spread_ticks:
            target = 0
            reason = "WideSpread"
            next_reference = None
        else:
            reference = self._reference_midpoint_x2

            if reference is None:
                target = 0
                reason = "Warmup"
            else:
                change_x2 = midpoint_x2 - reference

                if change_x2 >= threshold_x2:
                    target = self.config.target_lots
                    reason = "RisingPrice"
                elif change_x2 <= -threshold_x2:
                    target = -self.config.target_lots
                    reason = "FallingPrice"
                else:
                    target = 0
                    reason = "BelowThreshold"

            next_reference = midpoint_x2

        self._last_accepted = quote
        self._reference_midpoint_x2 = next_reference

        return PositionIntent(
            sequence=quote.sequence,
            timestamp_ns=quote.timestamp_ns,
            target_lots=target,
            reason=reason,
        )


def parse_integer(text: str) -> int:
    """Accept signed ASCII decimal integers, matching the Rust input."""
    token = text.strip()
    digits = token[1:] if token.startswith(("+", "-")) else token

    if not digits or any(character not in "0123456789" for character in digits):
        raise ValueError(f"invalid integer: {text!r}")

    return int(token)


def read_quotes(stream: TextIO) -> Iterator[Quote]:
    header = stream.readline()

    if header.rstrip("\r\n") != INPUT_HEADER:
        raise ValueError(f"expected CSV header: {INPUT_HEADER}")

    for line_number, line in enumerate(stream, start=2):
        fields = line.rstrip("\r\n").split(",")

        if len(fields) != 6:
            raise ValueError(
                f"line {line_number}: expected exactly six columns"
            )

        try:
            quote = Quote(*(parse_integer(field) for field in fields))
        except ValueError as error:
            raise ValueError(f"line {line_number}: {error}") from error

        yield quote


def write_decisions(
    quotes: Iterable[Quote],
    output: TextIO,
    config: MomentumConfig | None = None,
) -> int:
    strategy = Momentum(config)
    output.write(OUTPUT_HEADER + "\n")

    count = 0

    for line_number, quote in enumerate(quotes, start=2):
        try:
            intent = strategy.on_quote(quote)
        except ValueError as error:
            raise ValueError(f"line {line_number}: {error}") from error

        output.write(
            f"{intent.sequence},{intent.timestamp_ns},"
            f"{intent.target_lots},{intent.reason}\n"
        )
        count += 1

    return count


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Replay quotes through the Python momentum reference."
    )
    parser.add_argument("quotes", help="Path to a single-instrument quote CSV")
    args = parser.parse_args()

    try:
        with open(args.quotes, encoding="utf-8", newline="") as stream:
            count = write_decisions(read_quotes(stream), sys.stdout)

        sys.stdout.flush()
    except (OSError, ValueError) as error:
        print(f"dirac-reference: {error}", file=sys.stderr)
        return 1

    print(f"replayed {count} quotes", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
