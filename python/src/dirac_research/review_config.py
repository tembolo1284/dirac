"""Strict inputs for predeclared historical sensitivity studies."""

import json
import re

from .funding import decimal_value
from .history import INTERVAL_MS


def load_json(path):
    if path.stat().st_size > 64 * 1024:
        raise ValueError("configuration exceeds 64 KiB")

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    return json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=unique,
    )


def exact(document, keys):
    if (
        not isinstance(document, dict)
        or set(document) != set(keys.split())
    ):
        raise ValueError("unexpected configuration fields")


def number(value):
    if not isinstance(value, str):
        raise ValueError(
            "decimal assumptions must be JSON strings"
        )
    return decimal_value(value)


def integer(value, minimum, maximum):
    if (
        type(value) is not int
        or not minimum <= value <= maximum
    ):
        raise ValueError(
            "integer assumption outside supported range"
        )
    return value


def validate_plan(plan):
    exact(
        plan,
        "interval quantity entry_bps exit_bps "
        "max_hold_bars split_ms scenarios",
    )

    if plan["interval"] not in INTERVAL_MS:
        raise ValueError("unsupported interval")

    if (
        not number(plan["quantity"]) > 0
        or not number(plan["entry_bps"])
        > number(plan["exit_bps"]) >= 0
    ):
        raise ValueError("invalid quantity or thresholds")

    integer(plan["max_hold_bars"], 1, 100_000)
    integer(plan["split_ms"], 1, 10**15)

    if (
        not isinstance(plan["scenarios"], list)
        or not 1 <= len(plan["scenarios"]) <= 16
    ):
        raise ValueError("expected 1 to 16 scenarios")

    names = set()

    for scenario in plan["scenarios"]:
        exact(
            scenario,
            "name latency_bars cost_multiplier",
        )

        name = scenario["name"]
        if (
            not isinstance(name, str)
            or not re.fullmatch(
                r"[a-z][a-z0-9_]{0,31}", name
            )
            or name in names
        ):
            raise ValueError(
                "invalid or duplicate scenario name"
            )

        names.add(name)
        integer(scenario["latency_bars"], 1, 100)

        if not 1 <= number(
            scenario["cost_multiplier"]
        ) <= 10:
            raise ValueError(
                "cost stress must be between 1 and 10"
            )

    return plan


def validate_policy(policy):
    exact(
        policy,
        "min_closed_per_phase "
        "max_censored_fraction min_closed_net_bps",
    )

    integer(
        policy["min_closed_per_phase"],
        1,
        100_000,
    )

    if not 0 <= number(
        policy["max_censored_fraction"]
    ) <= 1:
        raise ValueError(
            "censored fraction must be between zero and one"
        )

    if number(policy["min_closed_net_bps"]) < 0:
        raise ValueError(
            "minimum net bps must be nonnegative"
        )

    return policy
