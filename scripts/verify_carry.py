#!/usr/bin/env python3
"""Compare Rust and Python carry costs with shared expected values."""

from __future__ import annotations

import csv
import difflib
import io
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python" / "src"))

from dirac_research.carry import CostInputs, estimate_costs


HEADER = [
    "case",
    "spot_entry_fee",
    "futures_entry_fee",
    "borrowed_spot_interest",
    "spot_cash_opportunity_cost",
    "collateral_opportunity_cost",
    "exit_and_settlement_reserve",
    "total",
]


def python_results(path: Path) -> tuple[str, int]:
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(HEADER)
    count = 0

    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            result = estimate_costs(
                CostInputs(
                    spot_entry_notional=int(row["spot_notional"]),
                    futures_entry_notional=int(row["futures_notional"]),
                    financed_spot_quote_atoms=int(row["financed_spot"]),
                    collateral_quote_atoms=int(row["collateral"]),
                    holding_period_ns=int(row["horizon_ns"]),
                    spot_entry_fee_bps=int(row["spot_fee_bps"]),
                    futures_entry_fee_bps=int(row["futures_fee_bps"]),
                    annual_financing_bps=int(row["financing_bps"]),
                    annual_spot_cash_hurdle_bps=int(row["spot_cash_bps"]),
                    annual_collateral_hurdle_bps=int(row["collateral_bps"]),
                    exit_reserve_quote_atoms=int(row["exit_reserve"]),
                )
            )

            actual = [
                result.carry_costs.spot_entry_fee,
                result.carry_costs.futures_entry_fee,
                result.borrowed_spot_interest,
                result.spot_cash_opportunity_cost,
                result.carry_costs.collateral_opportunity_cost,
                result.carry_costs.total(),
            ]

            expected = [
                int(row["expected_spot_fee"]),
                int(row["expected_futures_fee"]),
                int(row["expected_borrowed_interest"]),
                int(row["expected_spot_cash_cost"]),
                int(row["expected_collateral_cost"]),
                int(row["expected_total"]),
            ]

            if actual != expected:
                raise ValueError(
                    f"case {row['case']}: "
                    f"actual={actual}, expected={expected}"
                )

            writer.writerow(
                [
                    row["case"],
                    *actual[:5],
                    result.carry_costs.exit_and_settlement_reserve,
                    actual[5],
                ]
            )

            count += 1

    if count != 6:
        raise ValueError(f"expected six cases, found {count}")

    return output.getvalue(), count


def main() -> int:
    fixture = ROOT / "fixtures" / "carry-costs.csv"

    try:
        python, count = python_results(fixture)

        rust_run = subprocess.run(
            [
                "cargo",
                "run",
                "--quiet",
                "-p",
                "dirac-rv",
                "--example",
                "carry_fixture",
                "--",
                str(fixture),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

        if rust_run.returncode != 0:
            print(rust_run.stderr, file=sys.stderr, end="")
            raise RuntimeError("Rust carry fixture failed")

        rust = rust_run.stdout

        if rust != python:
            sys.stderr.writelines(
                difflib.unified_diff(
                    rust.splitlines(keepends=True),
                    python.splitlines(keepends=True),
                    fromfile="rust",
                    tofile="python",
                )
            )
            return 1

        destination = ROOT / "artifacts" / "carry"
        destination.mkdir(parents=True, exist_ok=True)

        (destination / "rust.csv").write_text(
            rust, encoding="utf-8"
        )
        (destination / "python.csv").write_text(
            python, encoding="utf-8"
        )

    except (OSError, ValueError, RuntimeError, KeyError) as error:
        print(f"carry verification failed: {error}", file=sys.stderr)
        return 1

    print(
        f"PASS: Rust and Python match all {count} expected carry cases."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
