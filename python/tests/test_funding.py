import csv
import io
import json
import tempfile
import unittest
import zipfile
from decimal import Decimal
from pathlib import Path

from dirac_research.funding import (
    FundingEvent,
    archive_events,
    read_funding,
)
from dirac_research.funding_normalize import (
    normalize_funding,
)
from dirac_research.history import month_bounds, sha256


ROOT = Path(__file__).resolve().parents[2]


class FundingTests(unittest.TestCase):
    def test_positive_and_negative_short_payment(self):
        event = FundingEvent(
            "BTCUSDT",
            1704067200000,
            8,
            Decimal("0.0001"),
            Decimal("40000"),
        )

        self.assertEqual(
            event.short_payment(Decimal("0.01")),
            Decimal("0.04"),
        )

        negative = FundingEvent(
            "BTCUSDT",
            event.funding_time_ms,
            8,
            Decimal("-0.0001"),
            event.payment_mark,
        )

        self.assertEqual(
            negative.short_payment(Decimal("0.01")),
            Decimal("-0.04"),
        )

    def test_missing_mark_is_not_zero_cash(self):
        event = FundingEvent(
            "BTCUSDT",
            1704067200000,
            8,
            Decimal("0.0001"),
        )

        self.assertIsNone(
            event.short_payment(Decimal("0.01"))
        )

    def test_fixture_contains_negative_rate_and_missing_mark(self):
        events = read_funding(
            ROOT / "fixtures/funding-events.csv"
        )

        self.assertEqual(len(events), 4)
        self.assertLess(events[-1].funding_rate, 0)
        self.assertIsNone(events[-1].payment_mark)

    def make_archive(
        self,
        root,
        duplicate=False,
        jitter=0,
    ):
        start, _ = month_bounds("2024-01")
        stream = io.StringIO()
        writer = csv.writer(stream)

        writer.writerow(
            [
                "calc_time",
                "funding_interval_hours",
                "last_funding_rate",
            ]
        )
        writer.writerow([start, 8, "0.0001"])
        writer.writerow(
            [
                (
                    start
                    if duplicate
                    else start + 8 * 3_600_000 + jitter
                ),
                8,
                "-0.0002",
            ]
        )

        path = root / "funding.zip"

        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(
                "funding.csv",
                stream.getvalue(),
            )

        entry = {
            "month": "2024-01",
            "symbol": "BTCUSDT",
            "timestamp_unit": "ms",
            "path": "funding.zip",
            "sha256": sha256(path),
        }

        return path, entry

    def manifest(self, entry):
        return {
            "schema": "dirac-binance-funding-v1",
            "symbol": "BTCUSDT",
            "quote_asset": "USDT",
            "product": "linear-perpetual",
            "start": "2024-01",
            "end": "2024-01",
            "entries": [entry],
        }

    def test_duplicate_archive_event_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path, entry = self.make_archive(
                Path(directory),
                duplicate=True,
            )

            with self.assertRaises(ValueError):
                list(archive_events(path, entry))

    def test_normalization_preserves_rates_and_missing_marks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, entry = self.make_archive(root)

            path = root / "manifest.json"
            path.write_text(
                json.dumps(self.manifest(entry))
            )

            output = root / "funding.csv"

            report = normalize_funding(path, output)

            self.assertEqual(report["events"], 2)
            self.assertEqual(
                report["interval_discontinuities"],
                0,
            )
            self.assertEqual(
                report["events_with_payment_mark"],
                0,
            )
            self.assertEqual(
                read_funding(output)[1].funding_rate,
                Decimal("-0.0002"),
            )

            entry["sha256"] = "0" * 64
            path.write_text(
                json.dumps(self.manifest(entry))
            )

            with self.assertRaises(ValueError):
                normalize_funding(
                    path,
                    root / "bad.csv",
                )

    def test_timestamp_jitter_is_reported_without_rounding(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, entry = self.make_archive(root, jitter=1)

            path = root / "manifest.json"
            path.write_text(
                json.dumps(self.manifest(entry))
            )

            report = normalize_funding(
                path,
                root / "funding.csv",
            )

            self.assertEqual(
                report["nonexact_intervals"],
                1,
            )
            self.assertEqual(
                report["max_interval_deviation_ms"],
                1,
            )
            self.assertEqual(
                report["interval_discontinuities"],
                0,
            )
            self.assertEqual(
                read_funding(
                    root / "funding.csv"
                )[1].funding_time_ms % 1000,
                1,
            )

    def test_nonfinite_rate_and_zero_interval_are_rejected(self):
        for rate, interval in [
            (Decimal("NaN"), 8),
            (Decimal("0.1"), 0),
        ]:
            with (
                self.subTest(
                    rate=rate,
                    interval=interval,
                ),
                self.assertRaises(ValueError),
            ):
                FundingEvent(
                    "BTCUSDT",
                    1704067200000,
                    interval,
                    rate,
                ).validate()


if __name__ == "__main__":
    unittest.main()
