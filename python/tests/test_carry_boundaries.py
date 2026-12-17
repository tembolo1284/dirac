"""Boundary checks matching the Rust carry model."""

import unittest
from dataclasses import replace

from dirac_research.basis import BasisError, U64_MAX, U128_MAX
from dirac_research.carry import (
    YEAR_NS,
    CostInputs,
    estimate_costs,
)


def inputs() -> CostInputs:
    return CostInputs(
        spot_entry_notional=100,
        futures_entry_notional=100,
        financed_spot_quote_atoms=0,
        collateral_quote_atoms=0,
        holding_period_ns=YEAR_NS,
        spot_entry_fee_bps=0,
        futures_entry_fee_bps=0,
        annual_financing_bps=0,
        annual_spot_cash_hurdle_bps=0,
        annual_collateral_hurdle_bps=0,
        exit_reserve_quote_atoms=0,
    )


class CarryBoundaryTests(unittest.TestCase):
    def test_large_principal_with_zero_rates(self) -> None:
        result = estimate_costs(
            replace(
                inputs(),
                spot_entry_notional=U128_MAX,
                futures_entry_notional=U128_MAX,
                financed_spot_quote_atoms=U128_MAX,
                collateral_quote_atoms=U128_MAX,
            )
        )

        self.assertEqual(result.carry_costs.total(), 0)

    def test_hundred_percent_fee(self) -> None:
        result = estimate_costs(
            replace(
                inputs(),
                spot_entry_fee_bps=10_000,
                futures_entry_fee_bps=10_000,
            )
        )

        self.assertEqual(result.carry_costs.spot_entry_fee, 100)
        self.assertEqual(result.carry_costs.futures_entry_fee, 100)

    def test_exact_fraction(self) -> None:
        result = estimate_costs(
            replace(
                inputs(),
                spot_entry_notional=10_000,
                spot_entry_fee_bps=1,
            )
        )

        self.assertEqual(result.carry_costs.spot_entry_fee, 1)

    def test_unused_borrowing_rate(self) -> None:
        result = estimate_costs(
            replace(inputs(), annual_financing_bps=U64_MAX)
        )

        self.assertEqual(result.borrowed_spot_interest, 0)
        self.assertEqual(result.carry_costs.total(), 0)

    def test_fee_intermediate_overflow(self) -> None:
        with self.assertRaises(BasisError) as caught:
            estimate_costs(
                replace(
                    inputs(),
                    spot_entry_notional=U128_MAX,
                    spot_entry_fee_bps=2,
                )
            )

        self.assertEqual(
            caught.exception.code,
            "ArithmeticOverflow",
        )

    def test_longer_holding_period(self) -> None:
        short = replace(
            inputs(),
            financed_spot_quote_atoms=100,
            annual_financing_bps=500,
            holding_period_ns=YEAR_NS // 365,
        )

        long = replace(short, holding_period_ns=YEAR_NS)

        short_cost = estimate_costs(short).carry_costs.total()
        long_cost = estimate_costs(long).carry_costs.total()

        self.assertGreaterEqual(long_cost, short_cost)
        self.assertEqual(long_cost, 5)


if __name__ == "__main__":
    unittest.main()
