import json
import tempfile
import unittest
from pathlib import Path

from dirac_research.quote_contract import (
    floor_notional,
    load_pair,
    matched_size,
)

ROOT = Path(__file__).resolve().parents[2]


class QuoteContractTests(unittest.TestCase):
    def setUp(self):
        self.spot, self.perp = load_pair(
            ROOT / "fixtures/quote-contracts.json"
        )

    def test_common_lot_rounds_down_without_residual(self):
        quantity, spot_lots, perp_lots = matched_size(
            self.spot,
            self.perp,
            1005000,
            2000,
            100,
        )

        self.assertEqual(
            (quantity, spot_lots, perp_lots),
            (1000000, 1000, 100),
        )
        self.assertEqual(
            spot_lots * self.spot.base_atoms_per_lot,
            perp_lots * self.perp.base_atoms_per_lot,
        )

    def test_capacity_and_zero_liquidity(self):
        self.assertEqual(
            matched_size(
                self.spot,
                self.perp,
                1005000,
                2000,
                3,
            ),
            (30000, 30, 3),
        )
        self.assertEqual(
            matched_size(
                self.spot,
                self.perp,
                1005000,
                2000,
                0,
            ),
            (0, 0, 0),
        )

    def test_minimum_notional_uses_floor(self):
        self.assertEqual(
            floor_notional(
                1, 99999999, self.spot
            ),
            0,
        )

    def test_incompatible_quote_scale_rejected(self):
        document = json.loads(
            (
                ROOT / "fixtures/quote-contracts.json"
            ).read_text(encoding="utf-8")
        )
        document["perpetual"][
            "quote_atoms_per_unit"
        ] = 1000

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "contracts.json"
            path.write_text(
                json.dumps(document),
                encoding="utf-8",
            )

            with self.assertRaises(ValueError):
                load_pair(path)

    def test_boolean_quantity_is_rejected(self):
        with self.assertRaises(ValueError):
            matched_size(
                self.spot,
                self.perp,
                True,
                2000,
                100,
            )
