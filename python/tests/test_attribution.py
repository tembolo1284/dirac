import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from decimal import Decimal as D
from pathlib import Path

from dirac_research.attribution import HOUR, attribute, load_events, payment, run, summary
from dirac_research.convergence import main as converge
from dirac_research.funding import FundingEvent, read_funding
from dirac_research.markouts import main as markouts
if __package__:
    from .test_convergence import demo
else:
    from test_convergence import demo

COST = dict(fee=D(1), finance=D(365), borrow=D(730), capital=D("36.5"))


def feed(mark=D(100), rate=D("0.0002")):
    times = [i * HOUR for i in (0, 8, 16, 24, 32)]
    return [FundingEvent("BTCUSDT", t, 8, rate, mark) for t in times], times


def scenario(name="A", side="high", second=True):
    row = dict(signal_ms=0, entry_ms=HOUR, side=side, hit_by_entry=False,
               moves={"24": dict(gross_bps=D(2), turnover=D(4))})
    books = {"A": {HOUR: D(100), 25*HOUR: D(110)}, "B": {HOUR: D(200), 25*HOUR: D(200)}}
    return attribute(name, row, "24", books, {"A": feed(), "B": feed() if second else None}, COST)


class AttributionTests(unittest.TestCase):
    def test_long_spot(self):
        r = scenario()
        self.assertEqual(r["funding_bps"], 6)
        self.assertEqual(r["financing_bps"], 1)
        self.assertEqual(r["net_bps"], D("2.9"))

    def test_reverse(self):
        r = scenario(side="low")
        self.assertEqual(r["funding_bps"], -6)
        self.assertEqual(r["borrow_bps"], D("2.2"))
        self.assertEqual(r["net_bps"], D("-10.3"))

    def test_pair(self):
        r = scenario("A-B")
        self.assertEqual(r["funding_bps"], D("1.5"))
        self.assertEqual(r["required_funding_bps"], D("3.6"))
        self.assertEqual(r["net_bps"], D("-2.1"))

    def test_partial_pair(self):
        bad = scenario("A-B", second=False)
        self.assertIsNone(bad["net_bps"])
        s = summary([scenario("A-B"), bad])
        self.assertEqual(s["complete"], 1)
        self.assertIsNone(s["mean_net_bps"])
        self.assertEqual(s["complete_only_bps"], D("-2.1"))

    def test_boundary_and_gap(self):
        for t in (8*HOUR-5000, 8*HOUR, 8*HOUR+5000):
            self.assertEqual(payment(feed(), HOUR, t, D(100), 1)["status"], "boundary_uncertain")
        self.assertIsNone(payment(feed(), HOUR, 35*HOUR, D(100), 1)["funding_bps"])

    def test_no_payment_vs_missing_mark(self):
        self.assertEqual(payment(feed(None), HOUR, 2*HOUR, D(100), 1)["funding_bps"], 0)
        self.assertIsNone(payment(feed(None), HOUR, 9*HOUR, D(100), 1)["funding_bps"])

    def test_negative_rate(self):
        r = payment(feed(D(110), D("-0.0001")), HOUR, 9*HOUR, D(100), -1)
        self.assertEqual(r["funding_bps"], D("1.1"))

    def test_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            demo(root)
            four, five = root/"four", root/"five"
            converge(["--batch03", tmp, "--z-threshold", "1.25", "--output", str(four)])
            markouts(["--batch03", tmp, "--report", str(four), "--output", str(five)])
            folder = root/"BTCUSDT-funding"
            rows = [dict(symbol=e.symbol, fundingTime=e.funding_time_ms,
                         fundingRate=str(e.funding_rate), markPrice="100")
                    for e in read_funding(folder/"funding.csv")]
            api = folder/"funding-api.json"
            api.write_text(json.dumps(rows))
            a = run(root, four, five, root, COST)
            b = run(root, four, five, root, COST)
            self.assertEqual(json.dumps(a, default=str), json.dumps(b, default=str))
            self.assertFalse(a["execution_authorized"])
            self.assertGreater(a["series"]["BTCUSDT"]["research"]["24"]["all"]["complete"], 0)
            self.assertEqual(a["series"]["ETHUSDT"]["research"]["24"]["all"]["complete"], 0)
            rows[0]["fundingRate"] = "0.9"
            api.write_text(json.dumps(rows))
            with self.assertRaisesRegex(ValueError, "disagree"):
                load_events(folder, "BTCUSDT", a, {})
            five.write_text(five.read_text().replace('"portfolio_pnl": false', '"portfolio_pnl": true'))
            with self.assertRaisesRegex(ValueError, "replay mismatch"):
                run(root, four, five, root, COST)
