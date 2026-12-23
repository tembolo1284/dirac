"""Exact units for spot and linear-perpetual quote screening."""

import json
import re
from dataclasses import dataclass, fields
from math import lcm


def integer(value, *, positive=False):
    if type(value) is not int or abs(value) > 10**18:
        raise ValueError("expected a bounded integer")
    if positive and value <= 0:
        raise ValueError("expected a positive integer")
    return value


def strict_json(path):
    if path.stat().st_size > 64 * 1024:
        raise ValueError("configuration too large")

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON field")
            result[key] = value
        return result

    return json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=unique,
    )


@dataclass(frozen=True)
class Contract:
    id: str
    kind: str
    base: str
    quote: str
    base_atoms_per_unit: int
    quote_atoms_per_unit: int
    base_atoms_per_lot: int
    price_tick_atoms: int
    min_lots: int
    max_lots: int
    min_notional_atoms: int

    def validate(self):
        for value in (self.id, self.base, self.quote):
            if (
                not isinstance(value, str)
                or not re.fullmatch(
                    r"[A-Za-z0-9:_-]{1,80}", value
                )
            ):
                raise ValueError(
                    "invalid contract identifier"
                )

        if (
            self.kind not in ("spot", "linear_perpetual")
            or self.base == self.quote
        ):
            raise ValueError("unsupported contract")

        for field in fields(self):
            if field.name not in (
                "id", "kind", "base", "quote"
            ):
                integer(
                    getattr(self, field.name),
                    positive=True,
                )

        if self.max_lots < self.min_lots:
            raise ValueError("invalid lot limits")


def load_pair(path):
    document = strict_json(path)

    if (
        not isinstance(document, dict)
        or set(document) != {"spot", "perpetual"}
    ):
        raise ValueError(
            "expected spot and perpetual contracts"
        )

    expected = {
        field.name for field in fields(Contract)
    }
    result = []

    for name in ("spot", "perpetual"):
        row = document[name]

        if (
            not isinstance(row, dict)
            or set(row) != expected
        ):
            raise ValueError(
                "unexpected contract fields"
            )

        item = Contract(**row)
        item.validate()
        result.append(item)

    spot, perpetual = result
    validate_pair(spot, perpetual)
    return spot, perpetual


def validate_pair(spot, perpetual):
    spot.validate()
    perpetual.validate()

    if (
        spot.kind != "spot"
        or perpetual.kind != "linear_perpetual"
        or spot.id == perpetual.id
        or spot.base != perpetual.base
        or spot.quote != perpetual.quote
        or spot.base_atoms_per_unit
        != perpetual.base_atoms_per_unit
        or spot.quote_atoms_per_unit
        != perpetual.quote_atoms_per_unit
    ):
        raise ValueError(
            "incompatible pair or unit scales"
        )


def matched_size(
    spot,
    perpetual,
    requested,
    spot_ask_lots,
    perpetual_bid_lots,
):
    validate_pair(spot, perpetual)
    integer(requested, positive=True)

    for size in (
        spot_ask_lots,
        perpetual_bid_lots,
    ):
        integer(size)
        if size < 0:
            raise ValueError("negative quote size")

    increment = lcm(
        spot.base_atoms_per_lot,
        perpetual.base_atoms_per_lot,
    )

    capacity = min(
        requested,
        min(spot_ask_lots, spot.max_lots)
        * spot.base_atoms_per_lot,
        min(
            perpetual_bid_lots,
            perpetual.max_lots,
        ) * perpetual.base_atoms_per_lot,
    )

    quantity = capacity // increment * increment

    return (
        quantity,
        quantity // spot.base_atoms_per_lot,
        quantity // perpetual.base_atoms_per_lot,
    )


def floor_notional(base_atoms, price_atoms, contract):
    """Quote atoms, rounded down for minimum-notional eligibility."""
    return (
        base_atoms
        * price_atoms
        // contract.base_atoms_per_unit
    )
