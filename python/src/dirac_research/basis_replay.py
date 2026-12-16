"""Event-driven replay using the independent Python basis reference."""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, replace
from typing import TextIO

from .basis import (
    Analysis,
    BasisError,
    Config,
    Costs,
    Instrument,
    Market,
    U64_MAX,
    analyze,
    validate_pair,
)
from .reference import Quote, parse_integer, require_integer


SECOND_NS = 1_000_000_000
DAY_NS = 86_400 * SECOND_NS
START_NS = 1_000 * SECOND_NS

INPUT_HEADER = (
    "event_ns,instrument_id,sequence,timestamp_ns,bid_ticks,"
    "ask_ticks,bid_lots,ask_lots,synchronized"
)

OUTPUT_HEADER = (
    "event_ns,status,spot_lots,futures_contracts,"
    "gross_quote_atoms,cost_quote_atoms,net_quote_atoms"
)


@dataclass(frozen=True)
class Event:
    evaluated_at_ns: int
    market: Market


class Replay:
    def __init__(
        self,
        spot: Instrument,
        future: Instrument,
        config: Config,
        costs: Costs,
    ) -> None:
        validate_pair(spot, future)
        config.validate()
        costs.total()

        self.spot = spot
        self.future = future
        self.config = config
        self.costs = costs
        self._books: dict[str, Market] = {}
        self._last_evaluation_ns: int | None = None

    def on_event(self, event: Event) -> tuple[str, Analysis | None]:
        require_integer(
            "event_ns", event.evaluated_at_ns, 0, U64_MAX
        )

        if (
            self._last_evaluation_ns is not None
            and event.evaluated_at_ns < self._last_evaluation_ns
        ):
            raise ValueError("event evaluation time cannot move backward")

        instrument_id = event.market.instrument_id

        if instrument_id not in (self.spot.id, self.future.id):
            raise ValueError("unknown replay instrument")

        previous = self._books.get(instrument_id)

        if previous is not None:
            if event.market.quote.sequence <= previous.quote.sequence:
                raise ValueError(
                    "instrument sequence must strictly increase"
                )

            if (
                event.market.quote.timestamp_ns
                < previous.quote.timestamp_ns
            ):
                raise ValueError(
                    "instrument quote timestamp cannot move backward"
                )

        self._last_evaluation_ns = event.evaluated_at_ns
        self._books[instrument_id] = event.market

        if len(self._books) < 2:
            return "Waiting", None

        try:
            result = analyze(
                self.spot,
                self.future,
                self._books[self.spot.id],
                self._books[self.future.id],
                replace(self.config, now_ns=event.evaluated_at_ns),
                self.costs,
            )
        except BasisError as error:
            return f"Rejected:{error.code}", None

        return result.status, result


def synthetic_replay() -> Replay:
    spot = Instrument(
        id="SYNTH-BTC-USD-SPOT",
        base_asset="BTC",
        quote_asset="USD",
        base_atoms_per_unit=100_000_000,
        quote_atoms_per_unit=100,
        base_atoms_per_lot=100_000,
        price_tick_quote_atoms=1,
        kind="Spot",
    )

    future = replace(
        spot,
        id="SYNTH-BTC-USD-90D",
        base_atoms_per_lot=1_000_000,
        kind="LinearDatedFuture",
        expiry_ns=START_NS + 90 * DAY_NS,
    )

    config = Config(
        futures_contracts=1,
        now_ns=START_NS,
        max_quote_age_ns=SECOND_NS,
        max_quote_skew_ns=SECOND_NS // 2,
        min_remaining_ns=DAY_NS,
        min_net_profit_quote_atoms=100,
    )

    costs = Costs(
        spot_entry_fee=100,
        futures_entry_fee=100,
        financing=500,
        collateral_opportunity_cost=100,
        exit_and_settlement_reserve=200,
    )

    return Replay(spot, future, config, costs)


def parse_event(text: str) -> Event:
    fields = text.rstrip("\r\n").split(",")

    if len(fields) != 9:
        raise ValueError("expected exactly nine columns")

    synchronization = fields[8].strip()

    if synchronization not in ("0", "1"):
        raise ValueError("synchronized must be 0 or 1")

    event_ns = parse_integer(fields[0])
    require_integer("event_ns", event_ns, 0, U64_MAX)

    quote = Quote(*(parse_integer(value) for value in fields[2:8]))

    return Event(
        evaluated_at_ns=event_ns,
        market=Market(
            instrument_id=fields[1].strip(),
            quote=quote,
            synchronized=synchronization == "1",
        ),
    )


def replay(stream: TextIO, output: TextIO) -> None:
    if stream.readline().rstrip("\r\n") != INPUT_HEADER:
        raise ValueError(f"expected CSV header: {INPUT_HEADER}")

    engine = synthetic_replay()
    output.write(OUTPUT_HEADER + "\n")

    for line_number, text in enumerate(stream, start=2):
        try:
            event = parse_event(text)
            status, result = engine.on_event(event)
        except ValueError as error:
            raise ValueError(f"line {line_number}: {error}") from error

        if result is None:
            output.write(f"{event.evaluated_at_ns},{status},,,,,\n")
        else:
            output.write(
                f"{event.evaluated_at_ns},{status},"
                f"{result.spot_lots},{result.futures_contracts},"
                f"{result.gross_quote_atoms},"
                f"{result.cost_quote_atoms},{result.net_quote_atoms}\n"
            )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Replay a synthetic spot-futures basis pair."
    )
    parser.add_argument("events")
    args = parser.parse_args()

    try:
        with open(args.events, encoding="utf-8", newline="") as stream:
            replay(stream, sys.stdout)

        sys.stdout.flush()
    except (OSError, ValueError) as error:
        print(f"basis-reference: {error}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
