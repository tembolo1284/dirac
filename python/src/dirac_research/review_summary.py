"""Summaries retain censoring and incomplete funding."""

from decimal import Decimal, localcontext

from .funding import decimal_value

COMPONENTS = (
    "gross_price_pnl",
    "slippage_cost",
    "spot_fees",
    "perpetual_fees",
    "financing_cost",
    "spot_cash_hurdle",
    "collateral_hurdle",
    "nonfunding_net",
)


def summarize(rows):
    result = {}

    with localcontext() as context:
        context.prec = 50

        for phase in ("train", "test"):
            selected = [
                row for row in rows
                if row["phase"] == phase
            ]
            closed = [
                row for row in selected
                if row["status"] == "closed"
            ]
            priced = [
                row for row in closed
                if row["funding_status"] == "complete"
            ]

            censored = len(selected) - len(closed)
            complete = (
                bool(closed)
                and len(priced) == len(closed)
            )

            total = None
            if complete:
                total = sum(
                    (
                        decimal_value(
                            str(row["net_economic_surplus"])
                        )
                        for row in priced
                    ),
                    Decimal(0),
                )

            notional = sum(
                (
                    row["spot_entry_notional"]
                    for row in closed
                ),
                Decimal(0),
            )

            net_bps = None
            if total is not None and notional > 0:
                net_bps = str(
                    total / notional * 10_000
                )

            result[phase] = {
                "opened": len(selected),
                "closed": len(closed),
                "censored": censored,
                "fully_priced_closed": len(priced),
                "censored_fraction": (
                    str(Decimal(censored) / len(selected))
                    if selected else None
                ),
                "closed_net": (
                    str(total)
                    if total is not None else None
                ),
                "closed_net_bps": net_bps,
                "closed_components": {
                    key: str(sum(
                        (row[key] for row in closed),
                        Decimal(0),
                    ))
                    for key in COMPONENTS
                },
                "funding_status_counts": {
                    status: sum(
                        row["funding_status"] == status
                        for row in closed
                    )
                    for status in sorted({
                        row["funding_status"]
                        for row in closed
                    })
                },
            }

    return result
