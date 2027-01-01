import json
import unittest
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from dirac_research import coinbase_audit as c

H = c.H
S = {9*H: {H, 3*H}, 10*H: {3*H, 4*H}}


def row(t, close=2):
    return [t//1000, 1, 3, 2, close, 4]


class AuditTests(unittest.TestCase):
    def test_calendar(self):
        slots = c.calendar()
        need = set.union(*slots.values())
        edges = need & {a for a, _ in c.ca.windows()[1:]}
        self.assertEqual((len(slots), len(need), len(edges)), (260, 781, 26))
        self.assertEqual(sum(bool(v & edges) for v in slots.values()), 51)
        self.assertEqual((max(need)-min(need))//H+1, 43755)

    def test_boundary(self):
        a = (H, 3*H, [row(3*H), row(2*H), row(H)])
        b = (3*H, 5*H, [row(5*H), row(4*H), row(3*H, Decimal("2.00"))])
        r, f = c.scan([a, b], S)
        self.assertEqual((r["status"], r["counts"]["usable"]), ("CLEAN", 4))
        self.assertEqual(r["counts"]["identical_repeats"], 1)
        self.assertEqual(r["counts"]["excluded_rows"], 2)
        self.assertIn(b"outside_history|at_end", f["exclusions.csv"])
        self.assertEqual(f["hours.csv"].splitlines()[1], b"3600000,7200000,1,3,2,2,4")
        self.assertEqual(c.number(Decimal("1.00000000000000000100")), "1.000000000000000001")
        self.assertEqual(c.number(2**53+1), "9007199254740993")

    def test_shared_conflict_and_spill(self):
        a = (H, 3*H, [row(H), row(2*H), row(3*H)])
        for tag, extra in [("overlap_only", []),
                           ("conflict", [row(3*H, Decimal("2.00000000000000001"))])]:
            r, _ = c.scan([a, (3*H, 5*H, [row(4*H)]+extra)], S)
            self.assertEqual(r["issues_ms"], {tag: [3*H]})
            self.assertEqual(r["required_unusable_ms"], [3*H])
            self.assertEqual(len(r["blocked_weeks_ms"]), 2)
            self.assertEqual(r["coverage"], "INCOMPLETE")

    def test_nonrequired_gap(self):
        r, _ = c.scan([(H, 5*H, [row(H), row(3*H), row(4*H)])], S)
        self.assertEqual(r["issues_ms"], {"missing": [2*H]})
        self.assertEqual((r["status"], r["coverage"]), ("REVIEW", "COMPLETE"))

    def test_repeats_and_schedule(self):
        r, _ = c.scan([(H, 5*H, [row(H), row(H)])], S)
        self.assertEqual(r["issues_ms"]["same_page_repeat"], [H])
        self.assertEqual(r["counts"]["usable"], 0)
        for bad in ([], [(H, 3*H, [])], [(2*H, 5*H, [])]):
            with self.assertRaises(ValueError):
                c.scan(bad, S)

    def test_invalid_values(self):
        for i, x, tag in [(0, 3601, "off_grid"), (1, 0, "bad_ohlc"),
                          (2, 1, "bad_ohlc"), (3, 4, "bad_ohlc"), (4, 0, "bad_ohlc"),
                          (5, -1, "negative_volume"), (5, 0, "zero_volume")]:
            v = row(H)
            v[i] = x
            r, _ = c.scan([(H, 5*H, [v])], S)
            self.assertIn(tag, r["issues_ms"])
            self.assertEqual(r["counts"]["usable"], 0)
        for v in [[], row(H, True), row(H, 2.0), row(H, Decimal("NaN")),
                  row(H, Decimal("Infinity")), [True, 1, 2, 1, 2, 1]]:
            with self.assertRaises(ValueError):
                c.scan([(H, 5*H, [v])], S)

    @patch.object(c, "calendar", return_value=S)
    @patch.object(c.ca, "windows", return_value=[(H, 5*H)])
    @patch.object(c.ca, "download", side_effect=AssertionError("network"))
    @patch.object(c.w, "review", side_effect=AssertionError("strategy"))
    def test_sealed_replay(self, *_):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base/"raw"
            page = root/str(H)
            page.mkdir(parents=True)
            raw = c.ca.encode([row(i*H) for i in range(1, 5)])
            meta = c.ca.describe(H, 5*H, raw, 1)
            (page/"body.json").write_bytes(raw)
            (page/"meta.json").write_bytes(c.ca.encode(meta))
            inv = c.ca.encode(dict(schema="dirac.coinbase-raw.v1", plan_sha256=c.ca.PLAN,
                                   pages=[meta], strategy_evaluated=False, execution_authorized=False))
            (root/"inventory.json").write_bytes(inv)
            pin = sha256(inv).hexdigest()
            for d in ("a", "b"):
                r = c.audit(root, pin, base/d)
                self.assertFalse(r["execution_authorized"] or r["strategy_evaluated"])
                self.assertEqual(r, json.loads((base/d/"report.json").read_bytes()))
            for name in ("hours.csv", "exclusions.csv", "report.json"):
                self.assertEqual((base/"a"/name).read_bytes(), (base/"b"/name).read_bytes())
            with self.assertRaises(FileExistsError):
                c.audit(root, pin, base/"a")
            with self.assertRaises(ValueError):
                c.audit(root, "0"*64, base/"bad")
            (page/"body.json").write_bytes(raw+b" ")
            with self.assertRaises(ValueError):
                c.audit(root, pin, base/"bad")
            self.assertFalse((base/"bad").exists())
