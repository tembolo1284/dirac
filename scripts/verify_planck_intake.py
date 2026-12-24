"""Independent oracle for canonical synthetic paper-intake evidence."""

import argparse
import hashlib
import json
from pathlib import Path

DOMAIN = "dirac-planck-paper-intent-v1"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest_record(record):
    digest = hashlib.sha256(
        (DOMAIN + "\n").encode("ascii")
    )

    for key, value in sorted(record.items()):
        for text in (key, value):
            data = text.encode("utf-8")
            digest.update(
                len(data).to_bytes(8, "big")
            )
            digest.update(data)

    return digest.hexdigest()


def verify(artifact_bytes, evidence, case):
    artifact = json.loads(artifact_bytes)
    basis = artifact["recorded_basis"]

    require(
        artifact["schema"]
        == "dirac-paper-day-handoff-v2",
        "wrong source schema",
    )
    require(
        artifact["instruction"] == "limit-day"
        and artifact["post_only"] is False,
        "wrong source instruction",
    )
    require(
        artifact["environment"] == "paper"
        and artifact["venue"] == "planck",
        "wrong source scope",
    )

    fields = [
        artifact["schema"],
        basis["proposal_id"],
        artifact["model_version"],
        "paper",
        "planck",
        "controlled-scenario",
        "recorded-replay",
        "buy",
        "limit-day",
        "false",
    ]

    require(
        hashlib.sha256(
            ("\n".join(fields) + "\n").encode()
        ).hexdigest()
        == artifact["proposal_id"],
        "source v2 identity",
    )

    require(
        set(evidence) == {
            "schema",
            "fingerprint",
            "record",
            "risk_approval",
            "execution_authorized",
        },
        "unexpected evidence fields",
    )
    require(
        evidence["schema"]
        == "dirac-planck-intake-evidence-v1",
        "wrong evidence schema",
    )
    require(
        evidence["risk_approval"] is False
        and evidence["execution_authorized"] is False,
        "evidence is not authorization",
    )

    expected = {
        "schema": DOMAIN,
        "proposal_id": artifact["proposal_id"],
        "model_version": artifact["model_version"],
        "artifact_sha256": hashlib.sha256(
            artifact_bytes
        ).hexdigest(),
        "run_id": case["run_id"],
        "source_sequence": case["selected_sequence"],
        "created_at_ns": basis["created_at_ns"],
        "valid_until_ns": basis["valid_until_ns"],
        "venue": "planck",
        "environment": "paper",
        "instance_id": "planck-loopback-001",
        "account_id": case["buyer_account_id"],
        "portfolio_id": "paper-portfolio-001",
        "leg_id": "spot-leg",
        "spec_version": basis["source"][
            "instrument_spec_version"
        ],
        "symbol_id": "1",
        "instrument_id": "CRYPTO:SPOT:BTC:USD",
        "destination_symbol": "BTC-USD",
        "quantity_atoms": "1",
        "quantity_scale": "8",
        "price_atoms": "1",
        "price_scale": "2",
        "minimum_lots": "1",
        "post_only": "false",
        "order_record": "|".join([
            "P1",
            "1",
            "register",
            "dirac-paper-order-001",
            "CRYPTO:SPOT:BTC:USD",
            "buy",
            case["order_lots"],
            "limit",
            case["price_ticks"],
            "day",
        ]),
    }

    record = evidence["record"]

    require(
        record == expected,
        "instruction, provenance, scope, units "
        "or order mismatch",
    )
    require(
        digest_record(record)
        == evidence["fingerprint"],
        "paper fingerprint mismatch",
    )
    require(
        record["proposal_id"]
        != evidence["fingerprint"],
        "proposal and intake identities must differ",
    )

    require(
        basis["scope"] == {
            "run_id": case["run_id"],
            "account_id": case["buyer_account_id"],
        },
        "source scope mismatch",
    )
    require(
        basis["quantity_lots"] == case["order_lots"]
        and basis["limit_price_ticks"]
        == case["price_ticks"],
        "source order mismatch",
    )

    instrument = basis["source"]["instrument"]

    require(
        int(instrument["base_atoms_per_lot"])
        * 10**8
        == int(instrument["base_atoms_per_unit"]),
        "base unit mismatch",
    )
    require(
        int(instrument["price_tick_quote_atoms"])
        * 100
        == int(instrument["quote_atoms_per_unit"]),
        "price unit mismatch",
    )

    print(
        "PASS: independent paper fingerprint, "
        "DAY instruction, scope and exact units."
    )
    print(
        "No approval, venue submission "
        "or recovered balances verified."
    )


def main():
    parser = argparse.ArgumentParser(
        description=__doc__
    )

    for name in ("artifact", "evidence", "case"):
        parser.add_argument(name, type=Path)

    args = parser.parse_args()

    verify(
        args.artifact.read_bytes(),
        json.loads(
            args.evidence.read_text(encoding="utf-8")
        ),
        json.loads(
            args.case.read_text(encoding="utf-8")
        ),
    )


if __name__ == "__main__":
    main()
