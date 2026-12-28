"""Offline long-spot/short-linear-perpetual spread economics."""

import argparse
import csv
import json
from bisect import bisect_left, bisect_right
from decimal import Decimal, localcontext
from pathlib import Path

from .funding import decimal_value, read_funding
from .history import INTERVAL_MS, RESEARCH_SYMBOLS, sha256
from .spread_costs import evaluate_costs, load_profile

HEADER = (
    "market,symbol,open_time_ms,available_at_ms,"
    "open,high,low,close,volume,trades"
).split(",")

TOLERANCE_MS = 5_000


def read_prices(path, market, step):
    rows = []

    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != HEADER:
            raise ValueError("unexpected candle header")

        for row in reader:
            if (
                len(rows) >= 200_000
                or None in row
                or None in row.values()
            ):
                raise ValueError("oversized or malformed candle file")

            time = int(row["open_time_ms"])
            op, high, low, close = [
                decimal_value(row[key])
                for key in ("open", "high", "low", "close")
            ]

            if (
                row["market"] != market
                or row["symbol"] not in RESEARCH_SYMBOLS
                or time < 0
                or time % step
                or int(row["available_at_ms"]) != time + step
                or low <= 0
                or low > min(op, close)
                or high < max(op, close)
                or low > high
                or decimal_value(row["volume"]) < 0
                or int(row["trades"]) < 0
            ):
                raise ValueError("invalid candle")

            if rows and (
                time != rows[-1][0] + step
                or row["symbol"] != rows[-1][1]
            ):
                raise ValueError(
                    "candle gap, duplicate, or mixed symbols"
                )

            rows.append((time, row["symbol"], op, close))

    if not rows:
        raise ValueError("empty candle file")
    return rows


def funding_result(events, times, entry, exit_time, quantity):
    left = bisect_right(times, entry)
    right = bisect_left(times, exit_time)
    selected = events[left:right]

    before = left - 1
    after = right
    bracketed = before >= 0 and after < len(events)

    schedule_ok = bracketed and all(
        abs(
            times[index]
            - times[index - 1]
            - events[index].interval_hours * 3_600_000
        ) <= TOLERANCE_MS
        for index in range(before + 1, after + 1)
    )

    nearby = events[
        max(0, before):min(len(events), after + 1)
    ]
    boundary = any(
        min(
            abs(event.funding_time_ms - entry),
            abs(event.funding_time_ms - exit_time),
        ) <= TOLERANCE_MS
        for event in nearby
    )

    missing = sum(
        event.payment_mark is None for event in selected
    )

    if boundary:
        status = "boundary_uncertain"
    elif not schedule_ok:
        status = "coverage_incomplete"
    elif missing:
        status = "missing_marks"
    else:
        status = "complete"

    observed = sum(
        (
            event.short_payment(quantity)
            for event in selected
            if event.payment_mark is not None
        ),
        Decimal(0),
    )

    return {
        "funding_status": status,
        "funding_events": len(selected),
        "missing_marks": missing,
        "observed_funding": str(observed),
    }


def study(
    spot,
    perpetual,
    events,
    profile,
    *,
    step,
    quantity,
    entry_bps,
    exit_bps,
    latency_bars=1,
    max_hold_bars=24,
    split_ms=None,
):
    if (
        not quantity.is_finite()
        or quantity <= 0
        or not entry_bps.is_finite()
        or not exit_bps.is_finite()
        or not entry_bps > exit_bps >= 0
        or latency_bars < 1
        or max_hold_bars < 1
    ):
        raise ValueError("invalid spread rules")

    profile.validate()

    if not spot or len(spot) != len(perpetual):
        raise ValueError("spot/perpetual coverage differs")

    if [
        (row[0], row[1]) for row in spot
    ] != [
        (row[0], row[1]) for row in perpetual
    ]:
        raise ValueError(
            "spot/perpetual timestamps or symbols differ"
        )

    if not events or any(
        event.symbol != spot[0][1] for event in events
    ):
        raise ValueError(
            "funding symbol differs or funding is empty"
        )

    for index, event in enumerate(events):
        event.validate()
        if (
            index
            and event.funding_time_ms
            <= events[index - 1].funding_time_ms
        ):
            raise ValueError("unordered funding events")

    if split_ms is not None and (
        split_ms % step
        or not spot[0][0] < split_ms <= spot[-1][0]
    ):
        raise ValueError(
            "split must be an interior candle boundary"
        )

    times = [event.funding_time_ms for event in events]
    records = []
    active = None
    pending_entry = None
    pending_exit = None
    discarded = 0
    phase = "train" if split_ms is not None else "research"

    def censor(status):
        records.append({
            **active,
            "status": status,
            "funding_status": "not_closed",
        })

    with localcontext() as context:
        context.prec = 50

        for s, p in zip(spot, perpetual):
            time, _, so, sc = s
            _, _, po, pc = p

            if (
                split_ms is not None
                and time >= split_ms
                and phase == "train"
            ):
                if active is not None:
                    censor("censored_split")

                discarded += int(pending_entry is not None)
                active = None
                pending_entry = None
                pending_exit = None
                phase = "test"

            if (
                pending_exit is not None
                and time >= pending_exit[0]
            ):
                costs = evaluate_costs(
                    quantity,
                    active["spot_entry"],
                    active["perpetual_entry"],
                    so,
                    po,
                    time - active["entry_ms"],
                    profile,
                )
                funding = funding_result(
                    events,
                    times,
                    active["entry_ms"],
                    time,
                    quantity,
                )

                net = None
                if funding["funding_status"] == "complete":
                    net = (
                        costs["nonfunding_net"]
                        + Decimal(funding["observed_funding"])
                    )

                records.append({
                    **active,
                    "status": "closed",
                    "exit_ms": time,
                    "exit_signal_ms": pending_exit[1],
                    "exit_reason": pending_exit[2],
                    "spot_exit": so,
                    "perpetual_exit": po,
                    **costs,
                    **funding,
                    "net_economic_surplus": net,
                })

                active = None
                pending_exit = None

            if (
                pending_entry is not None
                and time >= pending_entry[0]
            ):
                active = {
                    "phase": phase,
                    "entry_signal_ms": pending_entry[1],
                    "entry_ms": time,
                    "quantity": quantity,
                    "spot_entry": so,
                    "perpetual_entry": po,
                }
                pending_entry = None

            available = time + step

            if (
                split_ms is not None
                and phase == "train"
                and available >= split_ms
            ):
                continue

            premium = (pc / sc - 1) * 10_000
            due = available + latency_bars * step

            if active is not None and pending_exit is None:
                reason = None
                if premium <= exit_bps:
                    reason = "premium"
                elif (
                    available - active["entry_ms"]
                    >= max_hold_bars * step
                ):
                    reason = "holding_limit"

                if reason:
                    pending_exit = due, available, reason

            elif (
                active is None
                and pending_entry is None
                and premium >= entry_bps
            ):
                pending_entry = due, available

        if active is not None:
            censor("censored_end")

        discarded += int(pending_entry is not None)

    return records, discarded


def main():
    parser = argparse.ArgumentParser(description=__doc__)

    for name in (
        "spot", "perpetual", "funding", "costs", "output"
    ):
        parser.add_argument(
            "--" + name, type=Path, required=True
        )

    parser.add_argument(
        "--interval", choices=INTERVAL_MS, default="1h"
    )

    for name in ("quantity", "entry-bps", "exit-bps"):
        parser.add_argument(
            "--" + name, type=decimal_value, required=True
        )

    parser.add_argument("--latency-bars", type=int, default=1)
    parser.add_argument("--max-hold-bars", type=int, default=24)
    parser.add_argument("--split-ms", type=int)
    args = parser.parse_args()

    try:
        step = INTERVAL_MS[args.interval]
        input_names = ("spot", "perpetual", "funding", "costs")

        if args.output.resolve() in {
            getattr(args, name).resolve()
            for name in input_names
        }:
            raise ValueError("output must differ from all inputs")

        profile = load_profile(args.costs)
        spot = read_prices(args.spot, "spot", step)

        rows, discarded = study(
            spot,
            read_prices(args.perpetual, "perpetual", step),
            read_funding(args.funding),
            profile,
            step=step,
            quantity=args.quantity,
            entry_bps=args.entry_bps,
            exit_bps=args.exit_bps,
            latency_bars=args.latency_bars,
            max_hold_bars=args.max_hold_bars,
            split_ms=args.split_ms,
        )

        closed = [
            row for row in rows if row["status"] == "closed"
        ]
        priced = [
            row for row in closed
            if row["funding_status"] == "complete"
        ]

        with localcontext() as context:
            context.prec = 50
            total = None
            if closed and len(priced) == len(closed):
                total = sum(
                    (
                        row["net_economic_surplus"]
                        for row in priced
                    ),
                    Decimal(0),
                )

        rule_names = (
            "interval",
            "quantity",
            "entry_bps",
            "exit_bps",
            "latency_bars",
            "max_hold_bars",
            "split_ms",
        )

        report = {
            "mode": "historical_linear_spread_research",
            "symbol": spot[0][1],
            "quote_asset": "USDT",
            "closed": len(closed),
            "censored": len(rows) - len(closed),
            "fully_priced_closed": len(priced),
            "discarded_pending_entries": discarded,
            "closed_net_economic_surplus": total,
            "rules": {
                name: getattr(args, name)
                for name in rule_names
            },
            "cost_profile": profile.document(),
            "inputs": {
                name: sha256(getattr(args, name))
                for name in input_names
            },
            "trade_recommendations": False,
            "records": rows,
        }

        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, default=str, indent=2) + "\n",
            encoding="utf-8",
        )

        print(json.dumps(
            {
                key: value
                for key, value in report.items()
                if key != "records"
            },
            default=str,
            indent=2,
        ))

    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"spread research failed: {error}\n")


if __name__ == "__main__":
    main()
