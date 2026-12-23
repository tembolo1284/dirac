"""Render a research sweep as a compact Markdown report."""


def render(report):
    lines = [
        "# Historical spread review",
        "",
        f"Symbol: {report['symbol']}; quote asset: USDT.",
        "",
        f"Overall result: **{report['status']}**.",
        "",
        (
            "| Scenario | Phase | Closed | Censored | "
            "Priced | Closed net bps |"
        ),
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]

    for scenario in report["scenarios"]:
        for phase, item in scenario["summary"].items():
            net = item["closed_net_bps"]

            lines.append(
                f"| {scenario['name']} | {phase} | "
                f"{item['closed']} | {item['censored']} | "
                f"{item['fully_priced_closed']} | "
                f"{net if net is not None else 'unavailable'} |"
            )

    lines.extend([
        "",
        "## Review reasons",
        "",
    ])

    for scenario in report["scenarios"]:
        reasons = scenario["review"]["reasons"]
        description = (
            ", ".join(reasons)
            if reasons else "historical gates passed"
        )
        lines.append(
            f"- {scenario['name']}: {description}"
        )

    lines.extend([
        "",
        "Closed net bps divides closed-trade economic surplus by summed",
        "spot entry notionals. It is not portfolio return or annualized yield.",
        "Censored exposures and unfilled entry requests are not priced as zero.",
        "All scenarios are disclosed; none is selected as the best test result.",
        "A historical pass is not a statistical significance claim, live",
        "recommendation, risk approval, or executable order.",
        "",
    ])

    return "\n".join(lines)
