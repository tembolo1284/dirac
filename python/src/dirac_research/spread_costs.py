"""Explicit costs for matched long-spot, short-linear-perpetual research."""

import json
from dataclasses import asdict, dataclass, fields
from decimal import Decimal, localcontext
from pathlib import Path

from .funding import decimal_value

YEAR_MS = 365 * 86_400_000
BPS = Decimal(10_000)


@dataclass(frozen=True)
class CostProfile:
    name: str
    spot_fee_bps: Decimal
    perpetual_fee_bps: Decimal
    slippage_bps: Decimal
    financed_spot_bps: Decimal
    annual_financing_bps: Decimal
    annual_spot_cash_hurdle_bps: Decimal
    collateral_bps: Decimal
    annual_collateral_hurdle_bps: Decimal

    def validate(self):
        if not self.name or len(self.name) > 128:
            raise ValueError("invalid cost profile name")

        for field in fields(self):
            if field.name == "name":
                continue
            value = getattr(self, field.name)
            if not value.is_finite() or value < 0:
                raise ValueError(
                    "cost assumptions must be finite and nonnegative"
                )

        fractions = (
            self.spot_fee_bps,
            self.perpetual_fee_bps,
            self.financed_spot_bps,
            self.collateral_bps,
        )
        if any(value > BPS for value in fractions):
            raise ValueError("cost fraction outside supported range")
        if self.slippage_bps >= BPS:
            raise ValueError("slippage must be below 10000 bps")

    def document(self):
        return {
            name: str(value)
            for name, value in asdict(self).items()
        }


def load_profile(path: Path) -> CostProfile:
    document = json.loads(path.read_text(encoding="utf-8"))
    expected = {field.name for field in fields(CostProfile)}

    if (
        not isinstance(document, dict)
        or set(document) != expected
        or any(
            not isinstance(value, str)
            for value in document.values()
        )
    ):
        raise ValueError(
            "cost profile requires the exact named string fields"
        )

    profile = CostProfile(
        **{
            name: value if name == "name" else decimal_value(value)
            for name, value in document.items()
        }
    )
    profile.validate()
    return profile


def evaluate_costs(
    quantity,
    spot_entry,
    perpetual_entry,
    spot_exit,
    perpetual_exit,
    holding_ms,
    profile,
):
    profile.validate()

    values = (
        quantity,
        spot_entry,
        perpetual_entry,
        spot_exit,
        perpetual_exit,
    )
    if (
        any(not value.is_finite() or value <= 0 for value in values)
        or holding_ms <= 0
    ):
        raise ValueError(
            "positive quantity, prices and holding period required"
        )

    with localcontext() as context:
        context.prec = 50

        slip = profile.slippage_bps / BPS

        # Buy spot / sell perpetual, then sell spot / buy perpetual.
        se = spot_entry * (1 + slip)
        pe = perpetual_entry * (1 - slip)
        sx = spot_exit * (1 - slip)
        px = perpetual_exit * (1 + slip)

        gross = quantity * (
            spot_exit - spot_entry
            + perpetual_entry - perpetual_exit
        )
        executed = quantity * (sx - se + pe - px)

        spot_fees = (
            quantity * (se + sx) * profile.spot_fee_bps / BPS
        )
        perpetual_fees = (
            quantity * (pe + px)
            * profile.perpetual_fee_bps / BPS
        )

        spot_notional = quantity * se
        financed = (
            spot_notional * profile.financed_spot_bps / BPS
        )
        fraction = Decimal(holding_ms) / YEAR_MS

        financing = (
            financed
            * profile.annual_financing_bps / BPS
            * fraction
        )
        cash_hurdle = (
            (spot_notional - financed)
            * profile.annual_spot_cash_hurdle_bps / BPS
            * fraction
        )

        collateral = (
            quantity * pe * profile.collateral_bps / BPS
        )
        collateral_hurdle = (
            collateral
            * profile.annual_collateral_hurdle_bps / BPS
            * fraction
        )

        return {
            "gross_price_pnl": gross,
            "slippage_cost": gross - executed,
            "spot_fees": spot_fees,
            "perpetual_fees": perpetual_fees,
            "financing_cost": financing,
            "spot_cash_hurdle": cash_hurdle,
            "collateral_hurdle": collateral_hurdle,
            "nonfunding_net": (
                executed
                - spot_fees
                - perpetual_fees
                - financing
                - cash_hurdle
                - collateral_hurdle
            ),
            "spot_entry_notional": spot_notional,
        }
