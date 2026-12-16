"""Tests for exact basis valuation and event-driven replay."""

import io
import unittest
from dataclasses import replace
from pathlib import Path

from dirac_research.basis import (
    BasisError,
    Costs,
    Market,
    analyze,
)
from dirac_research.basis_replay import (
    START_NS,
    Event,
    replay,
    synthetic_replay,
)
from dirac_research.reference import Quote


ROOT = Path(__file__).resolve().parents[2]


def market(
    instrument_id: str,
    sequence: int = 1,
    timestamp_ns: int = START_NS,
    bid: int = 10_200_000,
    ask: int = 10_200_100,
    synchronized: bool = True,
) -> Market:
    return Market(
        instrument_id=instrument_id,
        quote=Quote(sequence, timestamp_ns, bid, ask, 100, 100),
        synchronized=synchronized,
    )


class BasisTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = synthetic_replay()

        self.spot_market = market(
            self.engine.spot.id,
            bid=9_999_900,
            ask=10_000_000,
        )
        self.futures_market = market(self.engine.future.id)

    def evaluate(self, **changes):
        arguments = {
            "spot": self.engine.spot,
            "future": self.engine.future,
            "spot_market": self.spot_market,
            "futures_market": self.futures_market,
            "config": self.engine.config,
            "costs": self.engine.costs,
        }
        arguments.update(changes)
        return analyze(**arguments)

    def test_matches_underlying_and_costs(self) -> None:
        result = self.evaluate()

        self.assertEqual(result.status, "Candidate")
        self.assertEqual(result.base_atoms, 1_000_000)
        self.assertEqual(result.spot_lots, 10)
        self.assertEqual(result.futures_contracts, 1)
        self.assertEqual(result.spot_purchase_quote_atoms, 100_000)
        self.assertEqual(
            result.futures_sale_notional_quote_atoms, 102_000
        )
        self.assertEqual(result.gross_quote_atoms, 2_000)
        self.assertEqual(result.cost_quote_atoms, 1_000)
        self.assertEqual(result.net_quote_atoms, 1_000)

    def test_costs_can_eliminate_edge(self) -> None:
        result = self.evaluate(
            costs=replace(self.engine.costs, financing=5_000)
        )

        self.assertEqual(result.status, "BelowThreshold")
        self.assertEqual(result.net_quote_atoms, -3_500)

    def test_threshold_is_inclusive(self) -> None:
        config = replace(
            self.engine.config,
            min_net_profit_quote_atoms=1_000,
        )
        self.assertEqual(
            self.evaluate(config=config).status, "Candidate"
        )

        config = replace(config, min_net_profit_quote_atoms=1_001)
        self.assertEqual(
            self.evaluate(config=config).status, "BelowThreshold"
        )

    def test_rejects_inexact_hedge(self) -> None:
        with self.assertRaises(BasisError) as caught:
            self.evaluate(
                spot=replace(
                    self.engine.spot,
                    base_atoms_per_lot=300_000,
                )
            )

        self.assertEqual(caught.exception.code, "InexactHedge")

    def test_conservative_fractional_rounding(self) -> None:
        spot = replace(
            self.engine.spot,
            base_atoms_per_unit=3,
            base_atoms_per_lot=1,
        )
        future = replace(
            self.engine.future,
            base_atoms_per_unit=3,
            base_atoms_per_lot=1,
        )

        result = self.evaluate(
            spot=spot,
            future=future,
            spot_market=market(spot.id, bid=9, ask=10),
            futures_market=market(future.id, bid=10, ask=11),
            costs=Costs(),
        )

        self.assertEqual(result.spot_purchase_quote_atoms, 4)
        self.assertEqual(
            result.futures_sale_notional_quote_atoms, 3
        )
        self.assertEqual(result.net_quote_atoms, -1)
        self.assertEqual(result.status, "BelowThreshold")

    def test_checked_cost_overflow(self) -> None:
        with self.assertRaises(BasisError) as caught:
            self.evaluate(
                costs=replace(
                    self.engine.costs,
                    financing=(1 << 128) - 1,
                )
            )

        self.assertEqual(caught.exception.code, "ArithmeticOverflow")


class ReplayTests(unittest.TestCase):
    def test_shared_fixture(self) -> None:
        output = io.StringIO()

        with (ROOT / "fixtures" / "basis-events.csv").open(
            encoding="utf-8", newline=""
        ) as stream:
            replay(stream, output)

        expected = (ROOT / "fixtures" / "basis-expected.csv").read_text(
            encoding="utf-8"
        )

        self.assertEqual(output.getvalue(), expected)

    def test_duplicate_event_does_not_advance_time(self) -> None:
        engine = synthetic_replay()

        engine.on_event(
            Event(START_NS, market(engine.spot.id))
        )

        with self.assertRaisesRegex(ValueError, "sequence"):
            engine.on_event(
                Event(
                    START_NS + 100,
                    market(
                        engine.spot.id,
                        sequence=1,
                        timestamp_ns=START_NS + 100,
                    ),
                )
            )

        status, _ = engine.on_event(
            Event(
                START_NS + 50,
                market(
                    engine.spot.id,
                    sequence=2,
                    timestamp_ns=START_NS + 50,
                ),
            )
        )

        self.assertEqual(status, "Waiting")

    def test_unhealthy_book_remains_unavailable(self) -> None:
        engine = synthetic_replay()

        engine.on_event(Event(START_NS, market(engine.spot.id)))
        engine.on_event(Event(START_NS, market(engine.future.id)))

        status, _ = engine.on_event(
            Event(
                START_NS + 100,
                market(
                    engine.spot.id,
                    sequence=2,
                    timestamp_ns=START_NS + 100,
                    synchronized=False,
                ),
            )
        )

        self.assertEqual(status, "Rejected:UnsynchronizedBook")

        status, _ = engine.on_event(
            Event(
                START_NS + 200,
                market(
                    engine.future.id,
                    sequence=2,
                    timestamp_ns=START_NS + 200,
                ),
            )
        )

        self.assertEqual(status, "Rejected:UnsynchronizedBook")

    def test_backward_quote_timestamp(self) -> None:
        engine = synthetic_replay()
        engine.on_event(Event(START_NS, market(engine.spot.id)))

        with self.assertRaisesRegex(ValueError, "quote timestamp"):
            engine.on_event(
                Event(
                    START_NS + 100,
                    market(
                        engine.spot.id,
                        sequence=2,
                        timestamp_ns=START_NS - 1,
                    ),
                )
            )

    def test_unknown_instrument(self) -> None:
        engine = synthetic_replay()

        with self.assertRaisesRegex(ValueError, "unknown"):
            engine.on_event(Event(START_NS, market("UNKNOWN")))


if __name__ == "__main__":
    unittest.main()
