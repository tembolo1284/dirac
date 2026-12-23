import copy
import tempfile
import unittest
from pathlib import Path

from dirac_research.review_config import (
    load_json,
    validate_plan,
    validate_policy,
)

ROOT = Path(__file__).resolve().parents[2]


class ReviewConfigTests(unittest.TestCase):
    def setUp(self):
        self.plan = load_json(
            ROOT / "fixtures/spread-review-plan.json"
        )

    def test_valid_configs(self):
        validate_plan(self.plan)
        validate_policy(load_json(
            ROOT / "fixtures/spread-review-policy.json"
        ))

    def test_duplicate_keys_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            path.write_text(
                '{"x": 1, "x": 2}',
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                load_json(path)

    def test_numbers_booleans_and_duplicate_scenarios_rejected(self):
        for key, value in (
            ("quantity", 1),
            ("split_ms", True),
            ("max_hold_bars", 0),
        ):
            plan = copy.deepcopy(self.plan)
            plan[key] = value

            with self.assertRaises(ValueError):
                validate_plan(plan)

        self.plan["scenarios"].append(
            self.plan["scenarios"][0]
        )
        with self.assertRaises(ValueError):
            validate_plan(self.plan)

    def test_cheaper_stress_is_rejected(self):
        self.plan["scenarios"][0][
            "cost_multiplier"
        ] = "0.5"

        with self.assertRaises(ValueError):
            validate_plan(self.plan)
