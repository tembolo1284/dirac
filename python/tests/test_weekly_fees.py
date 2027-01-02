import json
import unittest

from dirac_research import weekly_fees as f


class WeeklyFeesTests(unittest.TestCase):
    def setUp(self):
        path = f.weekly.ROOT / "coinbase-maker-fees-v1.json"
        self.rows = json.loads(path.read_bytes())["rows"]

    def test_fixture(self):
        r = f.report()
        self.assertEqual(r["target_bp"], 50)
        self.assertEqual(r["weighted_bp_exact"], "50")
        self.assertEqual((r["orders_at_target"], r["fills_at_target"]), (3, 12))
        self.assertEqual(r["per_order"], [dict(fills=n, bp_exact="50") for n in (1, 1, 10)])
        self.assertEqual(r["liquidity"], {"MAKER": 12})
        self.assertEqual(r["explicit_usd_fill_labels"], 0)
        self.assertTrue(r["synthetic_only"])
        for key in ("fee_currency_verified", "strategy_evaluated", "execution_authorized"):
            self.assertIs(r[key], False)

    def test_offsetting_commissions(self):
        self.rows[2][3] -= 100
        self.rows[3][3] += 100
        r = f.summarize(self.rows, 50)
        self.assertEqual(r["weighted_bp_exact"], "50")
        self.assertEqual((r["orders_at_target"], r["fills_at_target"]), (3, 10))

    def test_weighting_and_order(self):
        self.rows[1][3] = 40000
        r = f.summarize(self.rows, 50)
        self.assertEqual(r["weighted_bp_exact"], "35")
        self.assertEqual(r, f.summarize(reversed(self.rows), 50))

    def test_fractional_rate(self):
        self.assertEqual(f.summarize([[1, 1, 3000, 1, "MAKER", None]], 3)["weighted_bp_exact"], "10/3")

    def test_role_and_currency(self):
        self.rows[0][4:] = ["TAKER", "USD"]
        self.rows[1][4] = "UNCLASSIFIED"
        r = f.summarize(self.rows, 50)
        self.assertEqual(r["liquidity"], {"MAKER": 10, "TAKER": 1, "UNCLASSIFIED": 1})
        self.assertEqual(r["explicit_usd_fill_labels"], 1)
        self.assertIs(r["fee_currency_verified"], False)

    def test_duplicates_and_empty(self):
        for rows in ([], self.rows + self.rows[:1], self.rows + [[2, 1, 100, 1, "MAKER", None]]):
            with self.assertRaises(ValueError):
                f.summarize(rows, 50)

    def test_invalid(self):
        for index, value in ((0, True), (1, 0), (2, 0), (3, -1), (3, 1.0), (4, None), (5, "BTC")):
            row = self.rows[0].copy()
            row[index] = value
            with self.assertRaises(ValueError):
                f.summarize([row], 50)
        for target in (True, -1, 10000):
            with self.assertRaises(ValueError):
                f.summarize(self.rows, target)
