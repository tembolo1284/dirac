import csv
import json
import tempfile
import unittest
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from dirac_research import funding_coverage as fc
from dirac_research.funding import HEADER, FundingEvent, read_funding

BTC, _, SOL = fc.SYMS
MONTH = "2022-11"
START, END = fc.month_bounds(MONTH)


def event(hour, label=8, symbol=BTC, mark=Decimal("100")):
    return FundingEvent(symbol, START + hour * fc.H + 11, label, Decimal(".001"), mark)


def nov():
    return [event(i) for i in range(0, 720, 8)]


class CalendarTests(unittest.TestCase):
    def test_constant(self):
        row = fc.audit_month(BTC, MONTH, nov())
        self.assertEqual(row["gross_short_1_unit_usdt"], Decimal("9"))
        self.assertFalse(row["fixed_window_hold"])

    def test_missing_mark(self):
        rows = nov()
        rows[0] = replace(rows[0], payment_mark=None)
        result = fc.audit_month(BTC, MONTH, rows)
        self.assertIsNone(result["gross_short_1_unit_usdt"])
        self.assertEqual(result["missing_marks"], 1)

    def test_november_switches(self):
        slots = [(i, 8) for i in range(0, 212, 8)] + [(212, 4), (216, 4)]
        slots += [(i, 2) for i in range(220, 418, 2)]
        slots += [(i, 8) for i in range(424, 720, 8)]
        rows = [event(i, h, SOL) for i, h in slots]
        row = fc.audit_month(SOL, MONTH, rows)
        self.assertEqual(row["events"], 165)
        self.assertEqual([h for _, h in row["intervals"]], [8, 4, 2, 8])
        self.assertTrue(row["fixed_window_hold"])
        self.assertIsNone(row["gross_short_1_unit_usdt"])
        for bad in (rows[:29]+rows[30:], rows[:29]+[event(218, 2, SOL)]+rows[29:]):
            with self.assertRaises(ValueError):
                fc.audit_month(SOL, MONTH, bad)

    def test_edges_and_duplicates(self):
        rows = nov()
        for bad in (rows[1:], rows[:-1], rows[:1]+rows, rows+[event(720)],
                    [event(0, 4)]+rows[1:], [event(0, 8, SOL)]+rows[1:]):
            with self.assertRaises(ValueError):
                fc.audit_month(BTC, MONTH, bad)

    def test_tolerance(self):
        rows = nov()
        rows[0] = replace(rows[0], funding_time_ms=START+5000)
        fc.audit_month(BTC, MONTH, rows)
        rows[0] = replace(rows[0], funding_time_ms=START+5001)
        with self.assertRaises(ValueError):
            fc.audit_month(BTC, MONTH, rows)

    def test_calendar_totals(self):
        calendar = fc.months("2021-01", "2025-12")
        self.assertEqual([sum(len(fc.expected(s, m)) for m in calendar)
                          for s in fc.SYMS], [5478, 5478, 5553])


class MarkTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.raw, self.out, self.api = [folder / x for x in ("raw.csv", "out.csv", "api.json")]
        with self.raw.open("w", newline="") as stream:
            csv.writer(stream).writerows([HEADER, event(0, mark=None).row(),
                                           event(8, mark=None).row()])
        self.r = dict(symbol=BTC, fundingTime=START+11, fundingRate="0.0010", markPrice="101")

    def run_join(self, *rows):
        self.api.write_text(json.dumps(rows))
        return fc.join(self.raw, self.out, self.api, BTC)

    def test_exact_partial(self):
        self.assertEqual(self.run_join(self.r), fc.sha256(self.api))
        self.assertEqual([e.payment_mark for e in read_funding(self.out)], [Decimal(101), None])

    def test_reject_mismatch(self):
        for k, v in [("symbol", SOL), ("fundingTime", START), ("fundingRate", ".002"),
                     ("markPrice", "0"), ("markPrice", ""), ("markPrice", "NaN")]:
            with self.assertRaises(ValueError):
                self.run_join(dict(self.r, **{k: v}))

    def test_duplicates(self):
        with self.assertRaises(ValueError):
            self.run_join(self.r, self.r)
        self.api.write_text('[{"symbol":"X","symbol":"Y"}]')
        with self.assertRaisesRegex(ValueError, "duplicate JSON"):
            fc.join(self.raw, self.out, self.api, BTC)

    def test_wrong_digest(self):
        (self.raw.parent / "report.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "digest"):
            fc.build(self.raw.parent, "0"*64, self.out)
        self.assertFalse(self.out.exists())
