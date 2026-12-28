import unittest
from decimal import Decimal as D, localcontext

from dirac_research import carry_sensitivity as c
from dirac_research.funding import FundingEvent


class CarryTests(unittest.TestCase):
    def example(self, side="high", start=None, hold=8, mark=None,
                pair=False, rate="0.0001", slots=(0, 8, 16)):
        start = c.H if start is None else start
        names = ["BTCUSDT", "ETHUSDT"] if pair else ["BTCUSDT"]
        row = dict(series="-".join(names), signal_ms=0, entry_ms=start,
                   side=side, early="False")
        prices = {t: D(100) for t in (start, start+hold*c.H, 8*c.H)}
        spots = dict.fromkeys(names, prices)
        books = {s: (prices, {**prices, 8*c.H: D(110)}) for s in names}
        feeds = {}
        for s in names:
            times = [h*c.H for h in slots]
            feed = [FundingEvent(s, t, 8, D(rate), mark) for t in times]
            feeds[s] = feed, times
        with localcontext(prec=50):
            return c.evaluate(row, hold, books, spots, feeds)

    def test_short_perp_receives_positive_rate(self):
        x, flows = self.example(mark=D(120))
        self.assertEqual((x["status"], x["exact_fund"]), ("marked", D("1.2")))
        self.assertEqual(x["model_fund"], x["exact_fund"])
        self.assertEqual(flows[0][1], "short")
        self.assertGreater(x["finance"], 0)
        self.assertEqual(x["borrow"], 0)

    def test_proxy_never_fills_exact(self):
        x, flows = self.example()
        self.assertEqual((x["status"], x["model_fund"]), ("proxy", D("1.1")))
        self.assertIsNone(flows[0][4])
        self.assertIsNone(x["exact_net1"])
        self.assertIsNone(x["exact_fund"])

    def test_long_perp_and_negative_rate(self):
        x, _ = self.example(side="low")
        self.assertEqual(x["model_fund"], D("-1.1"))
        self.assertGreater(x["borrow"], 0)
        self.assertEqual(x["finance"], 0)
        self.assertEqual(self.example(rate="-0.0001")[0]["model_fund"], D("-1.1"))

    def test_pair_reverses_and_scales(self):
        x, flows = self.example(pair=True)
        self.assertEqual([f[-1] for f in flows], [D("0.55"), D("-0.55")])
        self.assertEqual(x["model_fund"], 0)
        self.assertIsNone(x["exact_net1"])

    def test_no_payment_is_covered(self):
        x, flows = self.example(hold=4)
        self.assertEqual((x["status"], x["exact_fund"], flows), ("no_payment", 0, []))
        self.assertEqual(x["exact_net1"], x["net1"])

    def test_endpoints(self):
        for start in (c.H*8, c.H*8-5000, c.H*8+5000):
            self.assertEqual(self.example(start=start, hold=1)[0]["status"], "boundary")
        x, _ = self.example(start=c.H*7, hold=1)
        self.assertEqual(x["status"], "boundary")
        self.assertIsNone(x["model_fund"])
        self.assertNotIn("net1", x)

    def test_no_bracket(self):
        x, _ = self.example(slots=(0, 8))
        self.assertEqual(x["status"], "gap")
        self.assertIsNone(c.summarize([x])["net1"])

    def test_fee_scenarios(self):
        x, _ = self.example()
        self.assertEqual(x["net0"]-x["net1"], 4)
        self.assertEqual(x["net1"]-x["net_1_5"], 8)
        self.assertEqual(x["net1"]-x["net5"], 16)
        self.assertLess(x["stress1"], x["net1"])

    def test_mixed_coverage(self):
        rows = [self.example(hold=4)[0], self.example()[0],
                self.example(start=0)[0], self.example(slots=(0, 8))[0]]
        s = c.summarize(rows)
        self.assertEqual((s["n"], s["usable"], s["proxy"], s["no_payment"]), (4, 2, 1, 1))
        self.assertIsNone(s["exact_all"])
        self.assertEqual(s["model_fund"], D("0.55"))
