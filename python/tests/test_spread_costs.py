import json
import tempfile
import unittest
from dataclasses import replace
from decimal import Decimal as D
from pathlib import Path

from dirac_research.spread_costs import (
    CostProfile,
    evaluate_costs,
    load_profile,
)


class SpreadCostsTests(unittest.TestCase):
    def profile(self):
        return CostProfile("test", *([D(0)] * 8))

    def test_equal_quantity_price_pnl(self):
        result = evaluate_costs(
            D(2),
            D(100),
            D(102),
            D(110),
            D(111),
            3600000,
            self.profile(),
        )
        self.assertEqual(result["nonfunding_net"], D(2))

    def test_four_adverse_executions_and_fees(self):
        profile = replace(
            self.profile(),
            slippage_bps=D(10),
            spot_fee_bps=D(10),
            perpetual_fee_bps=D(20),
        )
        result = evaluate_costs(
            D(1),
            D(100),
            D(100),
            D(100),
            D(100),
            3600000,
            profile,
        )
        self.assertEqual(result["slippage_cost"], D("0.4"))
        self.assertEqual(result["spot_fees"], D("0.2"))
        self.assertEqual(result["perpetual_fees"], D("0.4"))
        self.assertEqual(result["nonfunding_net"], D("-1"))

    def test_financing_and_equity_hurdle_do_not_double_count(self):
        profile = replace(
            self.profile(),
            financed_spot_bps=D(5000),
            annual_financing_bps=D(1000),
            annual_spot_cash_hurdle_bps=D(200),
        )
        result = evaluate_costs(
            D(1),
            D(100),
            D(100),
            D(100),
            D(100),
            365 * 86400000,
            profile,
        )
        self.assertEqual(result["financing_cost"], D(5))
        self.assertEqual(result["spot_cash_hurdle"], D(1))

    def test_invalid_assumptions_rejected(self):
        for value in (D(-1), D("NaN"), D(10001)):
            with self.assertRaises(ValueError):
                replace(
                    self.profile(),
                    financed_spot_bps=value,
                ).validate()

    def test_profile_rejects_json_numbers(self):
        document = self.profile().document()
        document["spot_fee_bps"] = 10

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "costs.json"
            path.write_text(
                json.dumps(document),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                load_profile(path)


if __name__ == "__main__":
    unittest.main()
