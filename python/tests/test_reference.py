"""Behavioral checks for the independent Python reference."""

import io
import unittest
from pathlib import Path

from dirac_research.reference import (
    I64_MAX,
    INPUT_HEADER,
    Momentum,
    MomentumConfig,
    Quote,
    read_quotes,
    write_decisions,
)


ROOT = Path(__file__).resolve().parents[2]


def quote(
    sequence: int,
    timestamp_ns: int,
    bid: int,
    ask: int,
) -> Quote:
    return Quote(sequence, timestamp_ns, bid, ask, 10, 10)


class ReferenceTests(unittest.TestCase):
    def test_fixture_matches_expected_decisions(self) -> None:
        output = io.StringIO()

        with (ROOT / "fixtures" / "quotes.csv").open(
            encoding="utf-8", newline=""
        ) as stream:
            count = write_decisions(read_quotes(stream), output)

        expected = (ROOT / "fixtures" / "expected.csv").read_text(
            encoding="utf-8"
        )

        self.assertEqual(count, 8)
        self.assertEqual(output.getvalue(), expected)

    def test_wide_spread_preserves_ordering(self) -> None:
        strategy = Momentum()

        strategy.on_quote(quote(1, 100, 100, 101))
        wide = strategy.on_quote(quote(2, 200, 100, 110))

        self.assertEqual(wide.target_lots, 0)
        self.assertEqual(wide.reason, "WideSpread")

        with self.assertRaisesRegex(ValueError, "sequence must increase"):
            strategy.on_quote(quote(2, 300, 110, 111))

        with self.assertRaisesRegex(ValueError, "timestamp cannot"):
            strategy.on_quote(quote(3, 199, 110, 111))

        warmup = strategy.on_quote(quote(3, 300, 110, 111))
        self.assertEqual(warmup.reason, "Warmup")

        rising = strategy.on_quote(quote(4, 400, 111, 112))
        self.assertEqual(rising.target_lots, 1)

    def test_rejected_quote_does_not_change_reference(self) -> None:
        strategy = Momentum()
        strategy.on_quote(quote(1, 100, 100, 101))

        with self.assertRaises(ValueError):
            strategy.on_quote(quote(1, 200, 200, 201))

        with self.assertRaises(ValueError):
            strategy.on_quote(quote(2, 99, 200, 201))

        decision = strategy.on_quote(quote(2, 200, 101, 102))
        self.assertEqual(decision.target_lots, 1)

    def test_half_tick_move_is_below_threshold(self) -> None:
        strategy = Momentum()
        strategy.on_quote(quote(1, 100, 100, 101))

        decision = strategy.on_quote(quote(2, 200, 100, 102))

        self.assertEqual(decision.target_lots, 0)
        self.assertEqual(decision.reason, "BelowThreshold")

    def test_equal_timestamps_are_accepted(self) -> None:
        strategy = Momentum()
        strategy.on_quote(quote(1, 100, 100, 101))

        decision = strategy.on_quote(quote(2, 100, 101, 102))

        self.assertEqual(decision.target_lots, 1)

    def test_large_midpoint_preserves_precision(self) -> None:
        large = quote(1, 100, I64_MAX - 1, I64_MAX)

        self.assertEqual(large.midpoint_x2, I64_MAX * 2 - 1)

    def test_rejects_invalid_quotes(self) -> None:
        invalid = [
            (1, 100, 102, 101, 10, 10),
            (1, 100, 0, 101, 10, 10),
            (1, 100, 100, 101, 0, 10),
            (1, 100, I64_MAX, I64_MAX + 1, 10, 10),
            (-1, 100, 100, 101, 10, 10),
        ]

        for values in invalid:
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    Quote(*values)

    def test_rejects_invalid_configuration(self) -> None:
        for parameters in [
            {"threshold_ticks": 0},
            {"target_lots": 0},
            {"max_spread_ticks": -1},
        ]:
            with self.subTest(parameters=parameters):
                with self.assertRaises(ValueError):
                    MomentumConfig(**parameters)

    def test_rejects_malformed_csv(self) -> None:
        invalid = [
            "",
            "wrong,header\n",
            INPUT_HEADER + "\n1,100,100,101,10\n",
            INPUT_HEADER + "\n1,100,100,101,10,10,extra\n",
            INPUT_HEADER + "\n1,100,1_000,1001,10,10\n",
        ]

        for text in invalid:
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    list(read_quotes(io.StringIO(text)))


if __name__ == "__main__":
    unittest.main()
