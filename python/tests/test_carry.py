"""Checks for financing and capital-cost assumptions."""

import unittest
from dataclasses import replace

from dirac_research.basis import BasisError
from dirac_research.carry import (
    YEAR_NS,
    CostInputs,
    estimate_costs,
)


def inputs() -> CostInputs:
    return CostInputs(
        spot_entry_notional=100_000,
        futures_entry_notional=102_000,
        financed_spot_quote_atoms=100_000,
        collateral_quote_atoms=20_000,
        holding_period_ns=YEAR_NS,
        spot_entry_fee_bps=10,
        futures_entry_fee_bps=5,
        annual_financing_bps=500,
        annual_spot_cash_hurdle_bps=400,
        annual_collateral_hurdle_bps=300,
        exit_reserve_quote_atoms=200,
    )


class CarryTests(unittest.TestCase):
    def test_annual_costs(self) -> None:
        result = estimate_costs(inputs())

        self.assertEqual(result.borrowed_spot_interest, 5_000)
        self.assertEqual(result.spot_cash_opportunity_cost, 0)
        self.assertEqual(result.carry_costs.spot_entry_fee, 100)
        self.assertEqual(result.carry_costs.futures_entry_fee, 51)
        self.assertEqual(
            result.carry_costs.collateral_opportunity_cost,
            600,
        )
        self.assertEqual(result.carry_costs.total(), 5_951)

    def test_partial_financing(self) -> None:
        result = estimate_costs(
            replace(
                inputs(),
                financed_spot_quote_atoms=80_000,
                collateral_quote_atoms=10_000,
                holding_period_ns=YEAR_NS // 365 * 90,
            )
        )

        self.assertEqual(result.borrowed_spot_interest, 987)
        self.assertEqual(result.spot_cash_opportunity_cost, 198)
        self.assertEqual(result.carry_costs.financing, 1_185)
        self.assertEqual(result.carry_costs.total(), 1_610)

    def test_cash_funded_spot(self) -> None:
        result = estimate_costs(
            replace(
                inputs(),
                financed_spot_quote_atoms=0,
                holding_period_ns=YEAR_NS // 365 * 90,
            )
        )

        self.assertEqual(result.borrowed_spot_interest, 0)
        self.assertEqual(result.spot_cash_opportunity_cost, 987)
        self.assertEqual(result.carry_costs.total(), 1_486)

    def test_fractional_charges_round_up(self) -> None:
        result = estimate_costs(
            CostInputs(
                spot_entry_notional=1,
                futures_entry_notional=1,
                financed_spot_quote_atoms=1,
                collateral_quote_atoms=1,
                holding_period_ns=1,
                spot_entry_fee_bps=1,
                futures_entry_fee_bps=1,
                annual_financing_bps=1,
                annual_spot_cash_hurdle_bps=1,
                annual_collateral_hurdle_bps=1,
                exit_reserve_quote_atoms=0,
            )
        )

        self.assertEqual(result.carry_costs.total(), 4)

    def test_invalid_configuration(self) -> None:
        invalid = [
            replace(inputs(), holding_period_ns=0),
            replace(inputs(), spot_entry_notional=0),
            replace(inputs(), financed_spot_quote_atoms=100_001),
            replace(inputs(), spot_entry_fee_bps=10_001),
        ]

        for case in invalid:
            with self.subTest(case=case):
                with self.assertRaises(BasisError) as caught:
                    estimate_costs(case)

                self.assertEqual(
                    caught.exception.code,
                    "InvalidConfiguration",
                )

    def test_intermediate_overflow(self) -> None:
        with self.assertRaises(BasisError) as caught:
            estimate_costs(
                replace(
                    inputs(),
                    spot_entry_notional=(1 << 128) - 1,
                    financed_spot_quote_atoms=(1 << 128) - 1,
                    annual_financing_bps=2,
                )
            )

        self.assertEqual(
            caught.exception.code,
            "ArithmeticOverflow",
        )

    def test_total_overflow(self) -> None:
        with self.assertRaises(BasisError) as caught:
            estimate_costs(
                replace(
                    inputs(),
                    exit_reserve_quote_atoms=(1 << 128) - 1,
                )
            )

        self.assertEqual(
            caught.exception.code,
            "ArithmeticOverflow",
        )


if __name__ == "__main__":
    unittest.main()
