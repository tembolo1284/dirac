import unittest
from fractions import Fraction
from unittest.mock import patch

from dirac_research import weekly_costs as c
from dirac_research import weekly_protocol as w

BASE = c.Costs(50, 50, 5, 5)


class WeeklyCostTests(unittest.TestCase):
    def test_frozen(self):
        self.assertEqual(BASE.gross_bp(), Fraction(44000000, 397801))
        self.assertEqual(BASE.gross_bp(20), Fraction(52000000, 397801))
        self.assertEqual(BASE.net_microbp(100, 100), -110000000)
        self.assertEqual(BASE.net_microbp(100, 101), -10549750)

    def test_protocol_parity(self):
        for entry in (1, 97, 10000, 10**20 + 3):
            for sale in range(entry, 2 * entry + 1, max(1, entry // 257)):
                for a, b in ((entry, sale), (sale, entry)):
                    self.assertEqual(BASE.net_microbp(a, b), w.net(a, b))

    def test_exact_boundary(self):
        for cost in (BASE, c.Costs(0, 0, 0, 0), c.Costs(0, 75, 3, 9)):
            ratio = 1 + cost.gross_bp() / c.D
            a, b = 2 * ratio.denominator, 2 * ratio.numerator
            self.assertEqual(cost.net_microbp(a, b), 0)
            self.assertLess(cost.net_microbp(a, b - 1), 0)
            self.assertGreater(cost.net_microbp(a, b + 1), 0)

    def test_rounding(self):
        cost = c.Costs(0, 0, 0, 0)
        a = 20_000_000_000
        for delta, expected in ((1, 0), (3, 2), (-1, 0), (-3, -2)):
            self.assertEqual(cost.net_microbp(a, a + delta), expected)

    def test_asymmetric(self):
        self.assertEqual(c.Costs(50, 0, 5, 0).net_microbp(1, 1), -55025000)
        self.assertEqual(c.Costs(0, 50, 0, 5).net_microbp(1, 1), -54975000)
        self.assertEqual(c.Costs(0, 25, 0, 0).net_microbp(1, 2), 9950000000)

    def test_invalid(self):
        for v in (0, True, None, -1, 1.0, "5", float("nan")):
            if v != 0:
                with self.assertRaises(ValueError):
                    BASE.gross_bp(v)
            for pair in ((v, 1), (1, v)):
                with self.assertRaises(ValueError):
                    BASE.net_microbp(*pair)
        for v in (True, None, -1, 10000, 5.0, "0", float("inf")):
            for i in range(4):
                args = [0] * 4
                args[i] = v
                with self.assertRaises(ValueError):
                    c.Costs(*args)

    def test_report(self):
        with patch.object(w, "review", side_effect=AssertionError):
            r = c.report()
        self.assertIs(r["strategy_evaluated"], False)
        self.assertIs(r["execution_authorized"], False)
        rows = r["cases"]
        self.assertEqual(r["primary"], "frozen")
        self.assertEqual(rows["frozen"]["break_even_microbp"], 110608068)
        self.assertEqual(rows["zero_cost"]["break_even_microbp"], 0)
        with patch.object(w, "encoded", return_value=b"changed"):
            with self.assertRaises(ValueError):
                c.report()
