"""Import payment marks from a saved official funding API response."""

import argparse
import csv
import json
from dataclasses import replace
from pathlib import Path

from .funding import HEADER, decimal_value, read_funding
from .history import sha256


def enrich_marks(
    funding_path: Path,
    response_path: Path,
    output: Path,
) -> dict:
    if output.resolve() in {
        funding_path.resolve(),
        response_path.resolve(),
    }:
        raise ValueError("output must differ from the inputs")

    if response_path.stat().st_size > 32 * 1024**2:
        raise ValueError("funding response is too large")

    response = json.loads(
        response_path.read_text(encoding="utf-8")
    )
    if not isinstance(response, list) or len(response) > 100_000:
        raise ValueError("expected a bounded funding response array")

    indexed = {}

    for row in response:
        if (
            not isinstance(row, dict)
            or type(row.get("fundingTime")) is not int
            or not isinstance(row.get("symbol"), str)
            or not isinstance(row.get("fundingRate"), str)
        ):
            raise ValueError("invalid funding response record")

        key = row["symbol"], row["fundingTime"]
        if key in indexed:
            raise ValueError("duplicate funding response event")

        mark_text = row.get("markPrice")
        if (
            mark_text not in (None, "")
            and not isinstance(mark_text, str)
        ):
            raise ValueError(
                "payment mark must be a decimal string"
            )

        mark = (
            None if mark_text in (None, "")
            else decimal_value(mark_text)
        )
        if mark is not None and mark <= 0:
            raise ValueError("payment mark must be positive")

        indexed[key] = decimal_value(row["fundingRate"]), mark

    events = read_funding(funding_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".part")
    added = 0
    missing = 0

    try:
        with temporary.open(
            "w", encoding="utf-8", newline=""
        ) as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(HEADER)

            for event in events:
                candidate = indexed.get((
                    event.symbol,
                    event.funding_time_ms,
                ))

                if candidate is not None:
                    rate, mark = candidate
                    if rate != event.funding_rate:
                        raise ValueError(
                            "API and archive funding rates disagree"
                        )

                    if mark is not None:
                        if (
                            event.payment_mark is not None
                            and event.payment_mark != mark
                        ):
                            raise ValueError(
                                "conflicting payment marks"
                            )

                        added += int(event.payment_mark is None)
                        event = replace(event, payment_mark=mark)

                missing += int(event.payment_mark is None)
                writer.writerow(event.row())

        report = {
            "events": len(events),
            "new_payment_marks": added,
            "missing_payment_marks": missing,
            "funding_sha256": sha256(funding_path),
            "api_response_sha256": sha256(response_path),
            "join": (
                "exact symbol and fundingTime; equal fundingRate"
            ),
        }

        temporary.replace(output)
        output.with_suffix(
            output.suffix + ".meta.json"
        ).write_text(
            json.dumps(report, indent=2) + "\n",
            encoding="utf-8",
        )
        return report

    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--funding", type=Path, required=True)
    parser.add_argument("--response", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    try:
        print(json.dumps(
            enrich_marks(
                args.funding,
                args.response,
                args.output,
            ),
            indent=2,
        ))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"funding mark import failed: {error}\n")


if __name__ == "__main__":
    main()
