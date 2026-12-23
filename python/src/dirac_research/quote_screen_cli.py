"""Offline bid/ask screening with explicit scenario assumptions."""

import argparse
import csv
import json
import re
from pathlib import Path

from .history import sha256
from .quote_contract import load_pair, strict_json
from .quote_screen import Book, screen, validate_rules
from .spread_costs import load_profile

BOOK_FIELDS = tuple(Book.__dataclass_fields__)

HEADER = [
    "case",
    "observed_ms",
    "spot_id",
    "perpetual_id",
] + [
    prefix + "_" + key
    for prefix in ("spot", "perpetual")
    for key in BOOK_FIELDS
]


def run(
    contracts_path,
    rules_path,
    costs_path,
    quotes_path,
):
    paths = {
        "contracts": contracts_path,
        "rules": rules_path,
        "costs": costs_path,
        "quotes": quotes_path,
    }
    hashes = {
        key: sha256(path)
        for key, path in paths.items()
    }

    spot, perpetual = load_pair(contracts_path)
    rules = validate_rules(
        strict_json(rules_path)
    )
    costs = load_profile(costs_path)

    records = []
    cases = set()

    with quotes_path.open(
        encoding="utf-8", newline=""
    ) as stream:
        reader = csv.DictReader(stream)

        if reader.fieldnames != HEADER:
            raise ValueError(
                "unexpected quote header"
            )

        for row in reader:
            if (
                len(records) >= 100_000
                or None in row
                or None in row.values()
            ):
                raise ValueError(
                    "oversized or malformed quote file"
                )

            case = row["case"]
            if (
                not re.fullmatch(
                    r"[a-z][a-z0-9_]{0,63}", case
                )
                or case in cases
            ):
                raise ValueError(
                    "invalid or duplicate case name"
                )
            cases.add(case)

            if (
                row["spot_id"] != spot.id
                or row["perpetual_id"] != perpetual.id
            ):
                raise ValueError(
                    "quote contract identity mismatch"
                )

            books = [
                Book(**{
                    key: int(
                        row[prefix + "_" + key]
                    )
                    for key in BOOK_FIELDS
                })
                for prefix in (
                    "spot", "perpetual"
                )
            ]

            records.append({
                "case": case,
                **screen(
                    spot,
                    perpetual,
                    *books,
                    int(row["observed_ms"]),
                    rules,
                    costs,
                ),
            })

    if not records:
        raise ValueError("empty quote file")

    if hashes != {
        key: sha256(path)
        for key, path in paths.items()
    }:
        raise ValueError(
            "input changed during screening"
        )

    sources = {
        name: sha256(
            Path(__file__).with_name(name)
        )
        for name in (
            "quote_contract.py",
            "quote_screen.py",
            "quote_screen_cli.py",
            "spread_costs.py",
            "funding.py",
            "history.py",
        )
    }

    return {
        "schema": "dirac-quote-scenario-v1",
        "base": spot.base,
        "quote": spot.quote,
        "spot_id": spot.id,
        "perpetual_id": perpetual.id,
        "inputs": hashes,
        "source_sha256": sources,
        "rules": rules,
        "cost_profile": costs.document(),
        "observations": len(records),
        "scenario_passes": sum(
            row["status"] == "scenario_screen_pass"
            for row in records
        ),
        "trade_recommendations": False,
        "execution_authorized": False,
        "records": records,
    }


def main():
    parser = argparse.ArgumentParser(
        description=__doc__
    )

    input_names = (
        "contracts",
        "rules",
        "costs",
        "quotes",
    )
    for name in (*input_names, "output"):
        parser.add_argument(
            "--" + name,
            type=Path,
            required=True,
        )

    args = parser.parse_args()

    try:
        if args.output.resolve() in {
            getattr(args, key).resolve()
            for key in input_names
        }:
            raise ValueError(
                "output collides with an input"
            )

        if args.output.exists():
            raise ValueError(
                "choose a new evidence output"
            )

        report = run(
            args.contracts,
            args.rules,
            args.costs,
            args.quotes,
        )
        text = json.dumps(
            report, indent=2
        ) + "\n"

        args.output.parent.mkdir(
            parents=True, exist_ok=True
        )
        with args.output.open(
            "x", encoding="utf-8"
        ) as stream:
            stream.write(text)

        print(
            f"Observations: {report['observations']}; "
            f"scenario passes: {report['scenario_passes']}"
        )
        print(f"Evidence: {args.output}")
        print(
            "Conditional research only; "
            "no order or approval issued."
        )

    except (OSError, ValueError, KeyError) as error:
        parser.exit(
            1, f"quote screen failed: {error}\n"
        )


if __name__ == "__main__":
    main()
