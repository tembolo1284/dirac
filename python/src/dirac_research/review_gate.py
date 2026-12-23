"""Historical evidence gates; never order authorization."""

from .funding import decimal_value
from .review_config import validate_policy


def assess(summary, policy):
    validate_policy(policy)
    reasons = []

    for phase in ("train", "test"):
        item = summary[phase]

        if (
            item["closed"]
            < policy["min_closed_per_phase"]
        ):
            reasons.append(
                f"{phase}:insufficient_closed"
            )

        if (
            item["fully_priced_closed"]
            != item["closed"]
        ):
            reasons.append(
                f"{phase}:incomplete_funding"
            )

        fraction = item["censored_fraction"]
        if (
            fraction is not None
            and decimal_value(fraction)
            > decimal_value(
                policy["max_censored_fraction"]
            )
        ):
            reasons.append(
                f"{phase}:excess_censoring"
            )

        net = item["closed_net_bps"]
        if net is None:
            reasons.append(
                f"{phase}:net_unavailable"
            )
        elif decimal_value(net) < decimal_value(
            policy["min_closed_net_bps"]
        ):
            reasons.append(
                f"{phase}:net_below_hurdle"
            )

    return {
        "status": (
            "rejected"
            if reasons else "historical_review_pass"
        ),
        "reasons": reasons,
        "execution_authorized": False,
    }
