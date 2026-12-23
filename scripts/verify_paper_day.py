"""Independent fixture identity and unit oracle.

Rust owns full artifact validation.
"""

import argparse
import hashlib
import json
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def v1_identity(basis):
    source = basis["source"]
    instrument = source["instrument"]
    config = basis["configuration"]
    sequence = int(basis["selected_sequence"])

    rows = [
        line.split(",")
        for line in basis["recorded_csv"].splitlines()[1:]
    ]
    row = next(
        row for row in rows
        if int(row[0]) == sequence
    )

    digest = hashlib.sha256()

    texts = [
        "dirac-paper-proposal-v1",
        "controlled-spot-buy-v1",
        "paper",
        "planck",
        "controlled-scenario",
        "recorded-replay",
        "buy",
        "post-only-gtc",
        basis["scope"]["run_id"],
        basis["scope"]["account_id"],
        source["dataset_id"],
        source["dataset_sha256"],
        source["source_venue"],
        source["stream_id"],
        source["generation"],
        instrument["id"],
        instrument["base_asset"],
        instrument["quote_asset"],
        "spot",
        "replaying",
    ]

    for text in texts:
        data = text.encode()
        digest.update(
            len(data).to_bytes(8, "big")
        )
        digest.update(data)

    unsigned = [
        source["instrument_spec_version"],
        instrument["base_atoms_per_unit"],
        instrument["quote_atoms_per_unit"],
        instrument["base_atoms_per_lot"],
        instrument["price_tick_quote_atoms"],
        config["quantity_lots"],
        config["max_receive_delay_ns"],
        config["proposal_ttl_ns"],
        row[0],
        row[1],
        row[2],
        row[5],
        row[6],
        basis["valid_until_ns"],
    ]

    signed = [
        config["bid_offset_ticks"],
        config["max_spread_ticks"],
        row[3],
        row[4],
        basis["limit_price_ticks"],
    ]

    for value in unsigned:
        digest.update(
            int(value).to_bytes(8, "big")
        )

    for value in signed:
        digest.update(
            int(value).to_bytes(
                8, "big", signed=True
            )
        )

    return digest.hexdigest()


def verify(document, case):
    fixed = {
        "schema": "dirac-paper-day-handoff-v2",
        "model_version": "controlled-spot-buy-day-v2",
        "environment": "paper",
        "venue": "planck",
        "purpose": "controlled-scenario",
        "input_mode": "recorded-replay",
        "side": "buy",
        "instruction": "limit-day",
        "post_only": False,
    }

    require(
        set(document)
        == set(fixed) | {
            "proposal_id", "recorded_basis"
        },
        "outer fields",
    )

    require(
        all(
            type(document[key]) is type(value)
            and document[key] == value
            for key, value in fixed.items()
        ),
        "instruction or scope changed",
    )

    basis = document["recorded_basis"]

    require(
        basis["schema"] == "dirac-paper-handoff-v1"
        and basis["instruction"] == "post-only-gtc",
        "v1 basis changed",
    )

    require(
        hashlib.sha256(
            basis["recorded_csv"].encode()
        ).hexdigest()
        == basis["source"]["dataset_sha256"],
        "dataset checksum",
    )

    require(
        v1_identity(basis) == basis["proposal_id"],
        "v1 identity",
    )

    fields = [
        fixed["schema"],
        basis["proposal_id"],
        fixed["model_version"],
        "paper",
        "planck",
        "controlled-scenario",
        "recorded-replay",
        "buy",
        "limit-day",
        "false",
    ]

    expected = hashlib.sha256(
        ("\n".join(fields) + "\n").encode()
    ).hexdigest()

    require(
        expected == document["proposal_id"]
        != basis["proposal_id"],
        "v2 identity",
    )

    require(
        case["handoff_schema"] == fixed["schema"]
        and case["instruction"] == fixed["instruction"]
        and case["post_only"] is False,
        "case instruction",
    )

    require(
        basis["scope"] == {
            "run_id": case["run_id"],
            "account_id": case["buyer_account_id"],
        },
        "case scope",
    )

    require(
        basis["selected_sequence"]
        == case["selected_sequence"],
        "case sequence",
    )

    require(
        basis["quantity_lots"]
        == case["order_lots"],
        "case quantity",
    )

    require(
        basis["limit_price_ticks"]
        == case["price_ticks"],
        "case price",
    )

    instrument = basis["source"]["instrument"]

    for key in (
        "base_atoms_per_unit",
        "base_atoms_per_lot",
        "quote_atoms_per_unit",
        "price_tick_quote_atoms",
    ):
        require(
            instrument[key] == case[key],
            "case units",
        )

    require(
        int(case["order_lots"])
        == int(case["fill_lots"])
        + int(case["cancel_lots"]),
        "partial fill totals",
    )

    base = (
        int(case["fill_lots"])
        * int(case["base_atoms_per_lot"])
    )
    numerator = (
        base
        * int(case["price_ticks"])
        * int(case["price_tick_quote_atoms"])
    )
    cash, remainder = divmod(
        numerator,
        int(case["base_atoms_per_unit"]),
    )

    require(
        remainder == 0
        and cash == 360
        and base == 4000,
        "expected $3.60 and 4000 satoshis",
    )

    require(
        int(case["execution_fee_quote_atoms"]) == 0,
        "zero simulated fee",
    )
    require(
        int(case["buyer_cash_delta_quote_atoms"])
        == -cash,
        "cash delta",
    )
    require(
        int(case["buyer_base_delta_atoms"]) == base,
        "BTC delta",
    )
    require(
        int(case["buyer_initial_cash_quote_atoms"])
        - cash
        == int(case["buyer_final_cash_quote_atoms"]),
        "cash arithmetic",
    )

    print(
        "PASS: independent v1/v2 identities, "
        "instruction, units and $3.60 fixture arithmetic."
    )
    print(
        "Expected accounting only; no venue fill "
        "or ledger recovery was verified."
    )


def main():
    parser = argparse.ArgumentParser(
        description=__doc__
    )
    parser.add_argument("artifact", type=Path)
    parser.add_argument("case", type=Path)
    args = parser.parse_args()

    verify(
        json.loads(
            args.artifact.read_text(encoding="utf-8")
        ),
        json.loads(
            args.case.read_text(encoding="utf-8")
        ),
    )


if __name__ == "__main__":
    main()
