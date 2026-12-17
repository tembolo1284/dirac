"""Fee, financing, and capital-cost reference calculations."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from .basis import (
    BasisError,
    Costs,
    U64_MAX,
    U128_MAX,
    require,
    unsigned,
)


YEAR_NS = 365 * 86_400 * 1_000_000_000
U32_MAX = (1 << 32) - 1


@dataclass(frozen=True)
class CostInputs:
    spot_entry_notional: int
    futures_entry_notional: int
    financed_spot_quote_atoms: int
    collateral_quote_atoms: int
    holding_period_ns: int
    spot_entry_fee_bps: int
    futures_entry_fee_bps: int
    annual_financing_bps: int
    annual_spot_cash_hurdle_bps: int
    annual_collateral_hurdle_bps: int
    exit_reserve_quote_atoms: int

    def validate(self) -> None:
        for value in (
            self.spot_entry_notional,
            self.futures_entry_notional,
            self.financed_spot_quote_atoms,
            self.collateral_quote_atoms,
            self.exit_reserve_quote_atoms,
        ):
            unsigned(value, U128_MAX, "InvalidConfiguration")

        for value in (
            self.holding_period_ns,
            self.annual_financing_bps,
            self.annual_spot_cash_hurdle_bps,
            self.annual_collateral_hurdle_bps,
        ):
            unsigned(value, U64_MAX, "InvalidConfiguration")

        for value in (
            self.spot_entry_fee_bps,
            self.futures_entry_fee_bps,
        ):
            unsigned(value, U32_MAX, "InvalidConfiguration")
            require(value <= 10_000, "InvalidConfiguration")

        require(
            self.spot_entry_notional > 0
            and self.futures_entry_notional > 0
            and self.holding_period_ns > 0
            and self.financed_spot_quote_atoms
            <= self.spot_entry_notional,
            "InvalidConfiguration",
        )


@dataclass(frozen=True)
class CostEstimate:
    carry_costs: Costs
    borrowed_spot_interest: int
    spot_cash_opportunity_cost: int


def rounded_charge(
    principal: int,
    rate: int,
    time_multiplier: int,
    denominator: int,
) -> int:
    numerator = principal * rate * time_multiplier

    require(numerator <= U128_MAX, "ArithmeticOverflow")

    exact = Fraction(numerator, denominator)
    return -(-exact.numerator // exact.denominator)


def estimate_costs(inputs: CostInputs) -> CostEstimate:
    inputs.validate()

    def annual(principal: int, rate: int) -> int:
        return rounded_charge(
            principal,
            rate,
            inputs.holding_period_ns,
            10_000 * YEAR_NS,
        )

    borrowed = annual(
        inputs.financed_spot_quote_atoms,
        inputs.annual_financing_bps,
    )

    cash_cost = annual(
        inputs.spot_entry_notional
        - inputs.financed_spot_quote_atoms,
        inputs.annual_spot_cash_hurdle_bps,
    )

    spot_carry = borrowed + cash_cost
    require(spot_carry <= U128_MAX, "ArithmeticOverflow")

    costs = Costs(
        spot_entry_fee=rounded_charge(
            inputs.spot_entry_notional,
            inputs.spot_entry_fee_bps,
            1,
            10_000,
        ),
        futures_entry_fee=rounded_charge(
            inputs.futures_entry_notional,
            inputs.futures_entry_fee_bps,
            1,
            10_000,
        ),
        financing=spot_carry,
        collateral_opportunity_cost=annual(
            inputs.collateral_quote_atoms,
            inputs.annual_collateral_hurdle_bps,
        ),
        exit_and_settlement_reserve=inputs.exit_reserve_quote_atoms,
    )

    costs.total()

    return CostEstimate(
        carry_costs=costs,
        borrowed_spot_interest=borrowed,
        spot_cash_opportunity_cost=cash_cost,
    )
