import json
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path

from dirac_research.review_config import load_json
from dirac_research.review_sweep import (
    run,
    stressed_profile,
    write_new,
)
from dirac_research.spread_costs import load_profile

ROOT = Path(__file__).resolve().parents[2]


class ReviewSweepTests(unittest.TestCase):
    def test_cost_stress_preserves_financed_and_collateral_fractions(self):
        profile = load_profile(
            ROOT / "fixtures/spread-costs.json"
        )
        stress = stressed_profile(
            profile, D(2)
        )

        self.assertEqual(
            stress.spot_fee_bps,
            profile.spot_fee_bps * 2,
        )
        self.assertEqual(
            stress.financed_spot_bps,
            profile.financed_spot_bps,
        )
        self.assertEqual(
            stress.collateral_bps,
            profile.collateral_bps,
        )

    def test_end_to_end_replay_preserves_all_scenarios(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.json"

            plan = load_json(
                ROOT / "fixtures/spread-review-plan.json"
            )
            plan["split_ms"] = 1704081600000
            path.write_text(
                json.dumps(plan),
                encoding="utf-8",
            )

            arguments = [
                ROOT / "fixtures" / name
                for name in (
                    "spread-spot.csv",
                    "spread-perpetual.csv",
                    "spread-review-funding.csv",
                    "spread-costs.json",
                )
            ] + [
                path,
                ROOT / "fixtures/spread-review-policy.json",
            ]

            report = run(*arguments)

            self.assertEqual(
                report, run(*arguments)
            )
            self.assertEqual(
                len(report["scenarios"]), 3
            )
            self.assertEqual(
                report["status"], "rejected"
            )
            self.assertFalse(
                report["trade_recommendations"]
            )
            self.assertIn(
                "spread_research.py",
                report["source_sha256"],
            )
            self.assertEqual(
                report["scenarios"][0][
                    "summary"
                ]["train"]["censored"],
                1,
            )

    def test_existing_evidence_cannot_be_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "result.json"

            write_new(path, "first")

            with self.assertRaises(FileExistsError):
                write_new(path, "second")

            self.assertEqual(
                path.read_text(encoding="utf-8"),
                "first",
            )
