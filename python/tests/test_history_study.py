import csv
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from dirac_research.history_study import study


ROOT = Path(__file__).resolve().parents[2]
SPOT = ROOT / "fixtures/history-spot.csv"
PERP = ROOT / "fixtures/history-perpetual.csv"


class StudyTests(unittest.TestCase):
    def test_prior_window_is_causal(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "study.csv"

            report = study(
                SPOT,
                PERP,
                output,
                lookback=2,
            )

            with output.open() as stream:
                rows = list(csv.DictReader(stream))

            self.assertEqual(rows[0]["zscore"], "")
            self.assertEqual(rows[1]["zscore"], "")
            self.assertEqual(
                Decimal(rows[2]["prior_mean_bps"]),
                Decimal(50),
            )
            self.assertEqual(
                Decimal(rows[2]["zscore"]),
                Decimal(-3),
            )
            self.assertEqual(rows[2]["status"], "watch")
            self.assertFalse(report["trade_recommendations"])

    def test_future_change_does_not_change_earlier_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            with PERP.open() as stream:
                reader = csv.DictReader(stream)
                names = reader.fieldnames
                rows = list(reader)

            rows[-1]["close"] = "500"
            rows[-1]["high"] = "501"

            changed = root / "changed.csv"

            with changed.open("w", newline="") as stream:
                writer = csv.DictWriter(
                    stream,
                    fieldnames=names,
                )
                writer.writeheader()
                writer.writerows(rows)

            before = root / "before.csv"
            after = root / "after.csv"

            study(SPOT, PERP, before, lookback=2)
            study(SPOT, changed, after, lookback=2)

            self.assertEqual(
                before.read_text().splitlines()[:-1],
                after.read_text().splitlines()[:-1],
            )

    def test_gap_resets_rolling_window(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lines = PERP.read_text().splitlines()

            changed = root / "gap.csv"
            changed.write_text(
                "\n".join(lines[:3] + lines[4:]) + "\n"
            )

            output = root / "study.csv"

            report = study(
                SPOT,
                changed,
                output,
                lookback=2,
            )

            self.assertEqual(
                report["unmatched_spot_rows"],
                1,
            )
            self.assertEqual(
                report["matched_gap_slots"],
                1,
            )

            with output.open() as stream:
                rows = list(csv.DictReader(stream))

            self.assertEqual(rows[2]["zscore"], "")

    def test_chronological_split_uses_availability_time(self):
        with tempfile.TemporaryDirectory() as directory:
            report = study(
                SPOT,
                PERP,
                Path(directory) / "study.csv",
                lookback=2,
                split_ms=1704081600000,
            )

            self.assertEqual(
                report["groups"]["train"]["rows"],
                3,
            )
            self.assertEqual(
                report["groups"]["test"]["rows"],
                3,
            )


if __name__ == "__main__":
    unittest.main()
