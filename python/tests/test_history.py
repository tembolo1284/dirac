import csv
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from dirac_research.history import (
    archive_candles,
    month_bounds,
    months,
    number,
    read_candles,
    sha256,
)
from dirac_research.history_download import download
from dirac_research.history_normalize import normalize


ROOT = Path(__file__).resolve().parents[2]


class HistoryTests(unittest.TestCase):
    def archive(
        self,
        root,
        market="spot",
        month="2025-01",
    ):
        start, _ = month_bounds(month)

        multiplier = (
            1000
            if market == "spot" and month >= "2025-01"
            else 1
        )

        text = io.StringIO()

        csv.writer(text).writerow(
            [
                start * multiplier,
                100,
                104,
                98,
                101,
                10,
                (start + 3_600_000) * multiplier - 1,
                1000,
                5,
                4,
                400,
                0,
            ]
        )

        path = root / "test.zip"

        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("test.csv", text.getvalue())

        entry = {
            "market": market,
            "symbol": "BTCUSDT",
            "interval": "1h",
            "month": month,
            "timestamp_unit": (
                "us" if multiplier == 1000 else "ms"
            ),
            "path": "test.zip",
            "sha256": sha256(path),
        }

        return path, entry

    def test_month_range(self):
        self.assertEqual(
            months("2024-12", "2025-02"),
            ["2024-12", "2025-01", "2025-02"],
        )

        with self.assertRaises(ValueError):
            months("2025-02", "2025-01")

    def test_microsecond_spot_and_millisecond_futures(self):
        for market in ("spot", "perpetual"):
            with (
                self.subTest(market=market),
                tempfile.TemporaryDirectory() as directory,
            ):
                path, entry = self.archive(
                    Path(directory),
                    market,
                )

                candle = list(
                    archive_candles(path, entry)
                )[0]

                self.assertEqual(
                    candle.open_time_ms,
                    month_bounds("2025-01")[0],
                )
                self.assertEqual(
                    candle.available_at_ms
                    - candle.open_time_ms,
                    3_600_000,
                )

    def test_wrong_timestamp_unit_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path, entry = self.archive(Path(directory))
            entry["timestamp_unit"] = "ms"

            with self.assertRaises(ValueError):
                list(archive_candles(path, entry))

    def test_invalid_numbers(self):
        for value in (
            "NaN",
            "Infinity",
            "-1",
            "broken",
            "1e1000",
        ):
            with (
                self.subTest(value=value),
                self.assertRaises(ValueError),
            ):
                number(value)

    def test_normalization_reports_missing_slots(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, entry = self.archive(root)

            manifest = {
                "schema": "dirac-binance-klines-v1",
                "symbol": "BTCUSDT",
                "quote_asset": "USDT",
                "interval": "1h",
                "start": "2025-01",
                "end": "2025-01",
                "entries": [entry],
            }

            source = root / "manifest.json"
            source.write_text(json.dumps(manifest))

            result = normalize(
                source,
                "spot",
                root / "candles.csv",
            )

            self.assertEqual(result["rows"], 1)
            self.assertEqual(result["missing_slots"], 743)

            self.assertEqual(
                len(
                    list(
                        read_candles(
                            root / "candles.csv",
                            "spot",
                            "1h",
                        )
                    )
                ),
                1,
            )

            entry["sha256"] = "0" * 64
            source.write_text(json.dumps(manifest))

            with self.assertRaises(ValueError):
                normalize(
                    source,
                    "spot",
                    root / "other.csv",
                )

    def test_fixture_loads(self):
        rows = list(
            read_candles(
                ROOT / "fixtures/history-spot.csv",
                "spot",
                "1h",
            )
        )

        self.assertEqual(len(rows), 6)

    def test_downloader_builds_verified_manifest(self):
        def fake_fetch(url, target, limit):
            target.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            if url.endswith(".CHECKSUM"):
                name = target.name.removesuffix(".CHECKSUM")
                target.write_text(
                    hashlib.sha256(b"demo").hexdigest()
                    + "  "
                    + name
                    + "\n"
                )
            else:
                target.write_bytes(b"demo")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            with patch(
                "dirac_research.history_download.fetch",
                side_effect=fake_fetch,
            ):
                download(
                    "BTCUSDT",
                    "1h",
                    "2024-01",
                    "2024-01",
                    root,
                )

            manifest = json.loads(
                (root / "manifest.json").read_text()
            )

            self.assertEqual(
                len(manifest["entries"]),
                2,
            )
            self.assertEqual(
                {
                    entry["market"]
                    for entry in manifest["entries"]
                },
                {"spot", "perpetual"},
            )


if __name__ == "__main__":
    unittest.main()
