import csv
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from dirac_research.episode_study import study_episodes


ROOT = Path(__file__).resolve().parents[2]
PREMIUM = ROOT / "fixtures/premium-episodes.csv"
FUNDING = ROOT / "fixtures/funding-events.csv"


def read_rows(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


class EpisodeTests(unittest.TestCase):
    def test_groups_flags_and_preserves_censoring(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "episodes.csv"

            report = study_episodes(
                PREMIUM,
                FUNDING,
                output,
            )
            rows = read_rows(output)

            self.assertEqual(report["episodes"], 4)
            self.assertEqual(
                report["closed_episodes"],
                2,
            )
            self.assertEqual(
                report["censored_episodes"],
                2,
            )
            self.assertEqual(
                rows[0]["watch_bars"],
                "2",
            )
            self.assertEqual(
                rows[2]["state"],
                "censored_gap",
            )
            self.assertEqual(
                rows[3]["state"],
                "censored_end",
            )
            self.assertEqual(
                rows[2]["exit_premium_bps"],
                "",
            )
            self.assertFalse(
                report["cash_pnl_available"]
            )

    def test_boundary_funding_is_excluded(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "episodes.csv"

            study_episodes(PREMIUM, FUNDING, output)
            row = read_rows(output)[0]

            self.assertEqual(
                row["observed_funding_events"],
                "1",
            )
            self.assertEqual(
                Decimal(
                    row["observed_funding_rate_sum_bps"]
                ),
                Decimal(1),
            )
            self.assertEqual(
                Decimal(
                    row["unit_short_funding_amount"]
                ),
                Decimal("0.01"),
            )

    def test_missing_mark_does_not_produce_cash_estimate(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "episodes.csv"

            study_episodes(PREMIUM, FUNDING, output)
            row = read_rows(output)[1]

            self.assertEqual(
                row["missing_payment_marks"],
                "1",
            )
            self.assertEqual(
                row["unit_short_funding_amount"],
                "",
            )
            self.assertEqual(
                Decimal(
                    row["observed_funding_rate_sum_bps"]
                ),
                Decimal(-2),
            )

    def test_later_funding_change_does_not_change_earlier_episode(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            changed = root / "funding.csv"

            changed.write_text(
                FUNDING.read_text().replace(
                    "-0.0002",
                    "-0.0009",
                )
            )

            before = root / "before.csv"
            after = root / "after.csv"

            study_episodes(PREMIUM, FUNDING, before)
            study_episodes(PREMIUM, changed, after)

            self.assertEqual(
                read_rows(before)[0],
                read_rows(after)[0],
            )

    def test_phase_boundary_censors_instead_of_crossing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            changed = root / "premium.csv"

            rows = read_rows(PREMIUM)
            rows[2]["phase"] = "test"

            for row in rows[3:]:
                row["phase"] = "test"

            with changed.open(
                "w",
                newline="",
            ) as stream:
                writer = csv.DictWriter(
                    stream,
                    fieldnames=list(rows[0]),
                )
                writer.writeheader()
                writer.writerows(rows)

            output = root / "episodes.csv"

            study_episodes(changed, FUNDING, output)

            self.assertEqual(
                read_rows(output)[0]["state"],
                "censored_phase",
            )

    def test_symbol_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            changed = root / "funding.csv"

            changed.write_text(
                FUNDING.read_text().replace(
                    "BTCUSDT",
                    "ETHUSDT",
                )
            )

            with self.assertRaises(ValueError):
                study_episodes(
                    PREMIUM,
                    changed,
                    root / "episodes.csv",
                )


if __name__ == "__main__":
    unittest.main()
