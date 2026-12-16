"""Independent reference for long-spot, short-dated-futures basis."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from .reference import Quote


U64_MAX = (1 << 64) - 1
U128_MAX = (1 << 128) - 1
I128_MAX = (1 << 127) - 1
I128_MIN = -(1 << 127)


class BasisError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def require(condition: bool, code: str) -> None:
    if not condition:
        raise BasisError(code)


def unsigned(value: int, maximum: int, code: str) -> None:
    require(type(value) is int and 0 <= value <= maximum, code)


def signed(value: int) -> int:
    require(I128_MIN <= value <= I128_MAX, "ArithmeticOverflow")
    return value


@dataclass(frozen=True)
class Instrument:
    id: str
    base_asset: str
    quote_asset: str
    base_atoms_per_unit: int
    quote_atoms_per_unit: int
    base_atoms_per_lot: int
    price_tick_quote_atoms: int
    kind: str
    expiry_ns: int = 0

    def validate(self) -> None:
        for identifier in (self.id, self.base_asset, self.quote_asset):
            require(
                isinstance(identifier, str)
                and bool(identifier)
                and identifier.isascii()
                and not any(character.isspace() for character in identifier),
                "InvalidInstrument",
            )

        require(self.base_asset != self.quote_asset, "InvalidInstrument")

        for value in (
            self.base_atoms_per_unit,
            self.quote_atoms_per_unit,
            self.base_atoms_per_lot,
            self.price_tick_quote_atoms,
        ):
            unsigned(value, U64_MAX, "InvalidInstrument")
            require(value > 0, "InvalidInstrument")

        require(
            self.kind in ("Spot", "LinearDatedFuture"),
            "InvalidInstrument",
        )

        unsigned(self.expiry_ns, U64_MAX, "InvalidInstrument")

        if self.kind == "LinearDatedFuture":
            require(self.expiry_ns > 0, "InvalidInstrument")


@dataclass(frozen=True)
class Market:
    instrument_id: str
    quote: Quote
    synchronized: bool

    def validate_for(
        self,
        instrument: Instrument,
        now_ns: int,
        max_age_ns: int,
    ) -> None:
        require(
            self.instrument_id == instrument.id,
            "InstrumentMismatch",
        )
        require(self.synchronized, "UnsynchronizedBook")
        require(self.quote.timestamp_ns <= now_ns, "FutureTimestamp")
        require(
            now_ns - self.quote.timestamp_ns <= max_age_ns,
            "StaleQuote",
        )


@dataclass(frozen=True)
class Config:
    futures_contracts: int
    now_ns: int
    max_quote_age_ns: int
    max_quote_skew_ns: int
    min_remaining_ns: int
    min_net_profit_quote_atoms: int

    def validate(self) -> None:
        for value in (
            self.futures_contracts,
            self.now_ns,
            self.max_quote_age_ns,
            self.max_quote_skew_ns,
            self.min_remaining_ns,
        ):
            unsigned(value, U64_MAX, "InvalidConfiguration")

        unsigned(
            self.min_net_profit_quote_atoms,
            U128_MAX,
            "InvalidConfiguration",
        )

        require(
            self.futures_contracts > 0
            and self.min_remaining_ns > 0
            and self.min_net_profit_quote_atoms > 0,
            "InvalidConfiguration",
        )


@dataclass(frozen=True)
class Costs:
    spot_entry_fee: int = 0
    futures_entry_fee: int = 0
    financing: int = 0
    collateral_opportunity_cost: int = 0
    exit_and_settlement_reserve: int = 0

    def total(self) -> int:
        values = (
            self.spot_entry_fee,
            self.futures_entry_fee,
            self.financing,
            self.collateral_opportunity_cost,
            self.exit_and_settlement_reserve,
        )

        for value in values:
            unsigned(value, U128_MAX, "ArithmeticOverflow")

        total = sum(values)
        require(total <= U128_MAX, "ArithmeticOverflow")
        return total


@dataclass(frozen=True)
class Analysis:
    status: str
    base_atoms: int
    spot_lots: int
    futures_contracts: int
    remaining_ns: int
    spot_purchase_quote_atoms: int
    futures_sale_notional_quote_atoms: int
    gross_quote_atoms: int
    cost_quote_atoms: int
    net_quote_atoms: int


def validate_pair(spot: Instrument, future: Instrument) -> None:
    spot.validate()
    future.validate()

    require(
        spot.kind == "Spot"
        and future.kind == "LinearDatedFuture"
        and spot.id != future.id
        and spot.base_asset == future.base_asset
        and spot.quote_asset == future.quote_asset
        and spot.base_atoms_per_unit == future.base_atoms_per_unit
        and spot.quote_atoms_per_unit == future.quote_atoms_per_unit,
        "IncompatibleProducts",
    )


def notional(
    price_ticks: int,
    instrument: Instrument,
    base_atoms: int,
    *,
    round_up: bool,
) -> int:
    numerator = (
        price_ticks
        * instrument.price_tick_quote_atoms
        * base_atoms
    )

    require(0 <= numerator <= U128_MAX, "ArithmeticOverflow")

    exact = Fraction(numerator, instrument.base_atoms_per_unit)

    if round_up:
        result = -(-exact.numerator // exact.denominator)
    else:
        result = exact.numerator // exact.denominator

    require(result <= U128_MAX, "ArithmeticOverflow")
    return result


def analyze(
    spot: Instrument,
    future: Instrument,
    spot_market: Market,
    futures_market: Market,
    config: Config,
    costs: Costs,
) -> Analysis:
    validate_pair(spot, future)
    config.validate()

    remaining_ns = future.expiry_ns - config.now_ns
    require(remaining_ns > 0, "ExpiredFuture")
    require(remaining_ns >= config.min_remaining_ns, "TooNearExpiry")

    spot_market.validate_for(
        spot, config.now_ns, config.max_quote_age_ns
    )
    futures_market.validate_for(
        future, config.now_ns, config.max_quote_age_ns
    )

    require(
        abs(
            spot_market.quote.timestamp_ns
            - futures_market.quote.timestamp_ns
        ) <= config.max_quote_skew_ns,
        "ExcessiveQuoteSkew",
    )

    base_atoms = (
        config.futures_contracts * future.base_atoms_per_lot
    )
    require(base_atoms <= U128_MAX, "ArithmeticOverflow")

    spot_lots, remainder = divmod(base_atoms, spot.base_atoms_per_lot)
    require(remainder == 0, "InexactHedge")
    require(spot_lots <= U64_MAX, "ArithmeticOverflow")

    require(
        spot_lots <= spot_market.quote.ask_lots
        and config.futures_contracts <= futures_market.quote.bid_lots,
        "InsufficientLiquidity",
    )

    spot_purchase = notional(
        spot_market.quote.ask_ticks,
        spot,
        base_atoms,
        round_up=True,
    )
    future_sale = notional(
        futures_market.quote.bid_ticks,
        future,
        base_atoms,
        round_up=False,
    )

    signed(spot_purchase)
    signed(future_sale)

    gross = signed(future_sale - spot_purchase)
    total_cost = costs.total()
    signed(total_cost)
    net = signed(gross - total_cost)

    status = (
        "Candidate"
        if net > 0 and net >= config.min_net_profit_quote_atoms
        else "BelowThreshold"
    )

    return Analysis(
        status=status,
        base_atoms=base_atoms,
        spot_lots=spot_lots,
        futures_contracts=config.futures_contracts,
        remaining_ns=remaining_ns,
        spot_purchase_quote_atoms=spot_purchase,
        futures_sale_notional_quote_atoms=future_sale,
        gross_quote_atoms=gross,
        cost_quote_atoms=total_cost,
        net_quote_atoms=net,
    )
