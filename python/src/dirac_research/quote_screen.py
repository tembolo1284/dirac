"""Scenario economics from synchronized top-of-book quotes."""

from dataclasses import dataclass
from decimal import Decimal, localcontext

from .funding import decimal_value
from .quote_contract import (
    floor_notional,
    integer,
    matched_size,
    validate_pair,
)
from .spread_costs import evaluate_costs


@dataclass(frozen=True)
class Book:
    exchange_ms: int
    received_ms: int
    bid_atoms: int
    ask_atoms: int
    bid_lots: int
    ask_lots: int

    def validate(self, contract):
        for name in self.__dataclass_fields__:
            value = integer(getattr(self, name))
            if value < 0:
                raise ValueError("negative book field")

        if not 0 < self.bid_atoms <= self.ask_atoms:
            raise ValueError("empty or crossed book")

        if (
            self.bid_atoms % contract.price_tick_atoms
            or self.ask_atoms % contract.price_tick_atoms
        ):
            raise ValueError("off-tick quote")

        if self.exchange_ms > self.received_ms:
            raise ValueError(
                "exchange timestamp exceeds receipt"
            )


def validate_rules(rules):
    expected = set(
        (
            "requested_base_atoms max_age_ms max_skew_ms "
            "horizon_ms exit_spot_atoms exit_perpetual_atoms "
            "assumed_funding_quote_atoms min_surplus_bps"
        ).split()
    )

    if (
        not isinstance(rules, dict)
        or set(rules) != expected
    ):
        raise ValueError(
            "unexpected screen rule fields"
        )

    for key in expected - {"min_surplus_bps"}:
        integer(
            rules[key],
            positive=key != "assumed_funding_quote_atoms",
        )

    if rules["horizon_ms"] > 30 * 86400000:
        raise ValueError(
            "screen horizon exceeds 30 days"
        )

    text = rules["min_surplus_bps"]
    if (
        not isinstance(text, str)
        or decimal_value(text) < 0
    ):
        raise ValueError(
            "minimum surplus must be a "
            "nonnegative decimal string"
        )

    return rules


def screen(
    spot,
    perpetual,
    spot_book,
    perp_book,
    observed_ms,
    rules,
    costs,
):
    validate_pair(spot, perpetual)
    validate_rules(rules)
    integer(observed_ms, positive=True)

    spot_book.validate(spot)
    perp_book.validate(perpetual)
    costs.validate()

    for book in (spot_book, perp_book):
        if book.received_ms > observed_ms:
            raise ValueError(
                "observation precedes quote receipt"
            )

    for contract, key in (
        (spot, "exit_spot_atoms"),
        (perpetual, "exit_perpetual_atoms"),
    ):
        if rules[key] % contract.price_tick_atoms:
            raise ValueError(
                "off-tick assumed exit"
            )

    reasons = []

    for label, book in (
        ("spot", spot_book),
        ("perpetual", perp_book),
    ):
        if (
            observed_ms - book.exchange_ms
            > rules["max_age_ms"]
            or observed_ms - book.received_ms
            > rules["max_age_ms"]
        ):
            reasons.append(
                label + ":stale_quote"
            )

    if max(
        abs(
            spot_book.exchange_ms
            - perp_book.exchange_ms
        ),
        abs(
            spot_book.received_ms
            - perp_book.received_ms
        ),
    ) > rules["max_skew_ms"]:
        reasons.append("pair:quote_skew")

    quantity, spot_lots, perp_lots = matched_size(
        spot,
        perpetual,
        rules["requested_base_atoms"],
        spot_book.ask_lots,
        perp_book.bid_lots,
    )

    if (
        spot_lots < spot.min_lots
        or perp_lots < perpetual.min_lots
    ):
        reasons.append(
            "pair:insufficient_matched_size"
        )

    for label, contract, price in (
        ("spot", spot, spot_book.ask_atoms),
        (
            "perpetual",
            perpetual,
            perp_book.bid_atoms,
        ),
    ):
        if floor_notional(
            quantity, price, contract
        ) < contract.min_notional_atoms:
            reasons.append(
                label + ":below_min_notional"
            )

    result = {
        "requested_base_atoms": rules[
            "requested_base_atoms"
        ],
        "matched_base_atoms": quantity,
        "spot_lots": spot_lots,
        "perpetual_lots": perp_lots,
        "observed_ms": observed_ms,
        "status": "rejected",
        "reasons": reasons,
        "trade_recommendation": False,
        "execution_authorized": False,
        "economics": None,
    }

    if reasons:
        return result

    with localcontext() as context:
        context.prec = 50

        quote_scale = Decimal(
            spot.quote_atoms_per_unit
        )
        quantity_units = (
            Decimal(quantity)
            / spot.base_atoms_per_unit
        )

        values = evaluate_costs(
            quantity_units,
            Decimal(spot_book.ask_atoms) / quote_scale,
            Decimal(perp_book.bid_atoms) / quote_scale,
            Decimal(rules["exit_spot_atoms"]) / quote_scale,
            Decimal(rules["exit_perpetual_atoms"])
            / quote_scale,
            rules["horizon_ms"],
            costs,
        )

        funding = (
            Decimal(
                rules["assumed_funding_quote_atoms"]
            ) / quote_scale
        )
        surplus = (
            values["nonfunding_net"] + funding
        )
        bps = (
            surplus
            / values["spot_entry_notional"]
            * 10000
        )

        premium = (
            Decimal(perp_book.bid_atoms)
            / spot_book.ask_atoms
            - 1
        ) * 10000

        result["economics"] = {
            **{
                key: str(value)
                for key, value in values.items()
            },
            "entry_premium_bps": str(premium),
            "assumed_funding_quote": str(funding),
            "scenario_surplus_quote": str(surplus),
            "scenario_surplus_bps": str(bps),
        }

        if bps < decimal_value(
            rules["min_surplus_bps"]
        ):
            reasons.append(
                "scenario:below_surplus_hurdle"
            )

        result["status"] = (
            "rejected"
            if reasons else "scenario_screen_pass"
        )

    return result
