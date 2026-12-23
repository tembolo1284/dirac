"""Run predeclared cost/delay scenarios and produce review evidence."""

import argparse
import json
import os
import tempfile
from dataclasses import replace
from decimal import localcontext
from pathlib import Path

from .funding import decimal_value, read_funding
from .history import INTERVAL_MS, sha256
from .review_config import (
    load_json,
    validate_plan,
    validate_policy,
)
from .review_gate import assess
from .review_render import render
from .review_summary import summarize
from .spread_costs import load_profile
from .spread_research import read_prices, study

RATE_FIELDS = (
    "spot_fee_bps",
    "perpetual_fee_bps",
    "slippage_bps",
    "annual_financing_bps",
    "annual_spot_cash_hurdle_bps",
    "annual_collateral_hurdle_bps",
)


def stressed_profile(profile, multiplier):
    with localcontext() as context:
        context.prec = 50
        changed = replace(
            profile,
            **{
                key: getattr(profile, key) * multiplier
                for key in RATE_FIELDS
            },
        )

    changed.validate()
    return changed


def run(
    spot_path,
    perpetual_path,
    funding_path,
    costs_path,
    plan_path,
    policy_path,
):
    paths = {
        "spot": spot_path,
        "perpetual": perpetual_path,
        "funding": funding_path,
        "costs": costs_path,
        "plan": plan_path,
        "policy": policy_path,
    }
    inputs = {
        name: sha256(path)
        for name, path in paths.items()
    }

    plan = validate_plan(load_json(plan_path))
    policy = validate_policy(load_json(policy_path))
    step = INTERVAL_MS[plan["interval"]]

    spot = read_prices(spot_path, "spot", step)
    perpetual = read_prices(
        perpetual_path, "perpetual", step
    )
    events = read_funding(funding_path)
    base = load_profile(costs_path)

    scenarios = []

    for scenario in plan["scenarios"]:
        profile = stressed_profile(
            base,
            decimal_value(
                scenario["cost_multiplier"]
            ),
        )

        rows, discarded = study(
            spot,
            perpetual,
            events,
            profile,
            step=step,
            quantity=decimal_value(plan["quantity"]),
            entry_bps=decimal_value(plan["entry_bps"]),
            exit_bps=decimal_value(plan["exit_bps"]),
            latency_bars=scenario["latency_bars"],
            max_hold_bars=plan["max_hold_bars"],
            split_ms=plan["split_ms"],
        )

        summary = summarize(rows)

        scenarios.append({
            **scenario,
            "cost_profile": profile.document(),
            "summary": summary,
            "review": assess(summary, policy),
            "discarded_pending_entries": discarded,
            "records": rows,
        })

    if inputs != {
        name: sha256(path)
        for name, path in paths.items()
    }:
        raise ValueError("input changed during study")

    sources = {
        path.name: sha256(path)
        for path in sorted(
            Path(__file__).parent.glob("*.py")
        )
    }

    passed = all(
        scenario["review"]["status"]
        == "historical_review_pass"
        for scenario in scenarios
    )

    return {
        "schema": "dirac-historical-review-v1",
        "symbol": spot[0][1],
        "quote_asset": "USDT",
        "inputs": inputs,
        "source_sha256": sources,
        "plan": plan,
        "policy": policy,
        "status": (
            "historical_review_pass"
            if passed else "rejected"
        ),
        "trade_recommendations": False,
        "execution_authorized": False,
        "scenarios": scenarios,
    }


def write_new(path, content):
    """Publish a complete file without overwriting prior evidence."""
    path.parent.mkdir(parents=True, exist_ok=True)

    descriptor, temporary = tempfile.mkstemp(
        dir=path.parent,
        prefix=".review-",
    )

    try:
        with os.fdopen(
            descriptor, "w", encoding="utf-8"
        ) as stream:
            stream.write(content)

        os.link(temporary, path)

    finally:
        Path(temporary).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__
    )

    input_names = (
        "spot",
        "perpetual",
        "funding",
        "costs",
        "plan",
        "policy",
    )
    for name in (*input_names, "output"):
        parser.add_argument(
            "--" + name,
            type=Path,
            required=True,
        )

    args = parser.parse_args()
    markdown = args.output.with_suffix(".md")

    try:
        if (
            args.output.suffix != ".json"
            or args.output.exists()
            or markdown.exists()
        ):
            raise ValueError(
                "choose a new .json output "
                "and unused .md sibling"
            )

        for name in input_names:
            if getattr(args, name).resolve() in (
                args.output.resolve(),
                markdown.resolve(),
            ):
                raise ValueError(
                    "output collides with an input"
                )

        report = run(
            args.spot,
            args.perpetual,
            args.funding,
            args.costs,
            args.plan,
            args.policy,
        )

        write_new(
            args.output,
            json.dumps(
                report,
                default=str,
                indent=2,
            ) + "\n",
        )
        write_new(markdown, render(report))

        print(
            f"Historical review: {report['status']}"
        )
        print(f"Evidence: {args.output}")
        print(f"Report: {markdown}")
        print(
            "No recommendation, approval, or order issued."
        )

    except (OSError, ValueError, KeyError) as error:
        parser.exit(
            1, f"review failed: {error}\n"
        )


if __name__ == "__main__":
    main()
