import tempfile
import unittest
from datetime import datetime, timezone
from decimal import Decimal as D
from pathlib import Path

from dirac_research import regimes as r


class RegimesTests(unittest.TestCase):
    def test_flat_and_ties(self):
        raw = r.features([D(10)]*25, [D(2)]*25, 24)
        self.assertEqual(raw, (0, 0, 0))
        self.assertEqual(r.classify(raw, raw, D(0), 0),
                         ("low", "choppy", "ordinary", "zero", "weekday", "00-06"))

    def test_known_jump(self):
        raw = r.features([D(100)]*24 + [D(101)], [D(3)]*24 + [D(-2)], 24)
        self.assertEqual(raw, (100, 1, 5))
        self.assertEqual(r.classify(raw, (99, 0, 4), -2, 0)[:4],
                         ("high", "directional", "extreme", "negative"))

    def test_only_signal_history(self):
        p = [D(10+i%3) for i in range(40)]
        x = [D(i%7) for i in range(40)]
        before = r.features(p, x, 30)
        for i in (0, 5, 31, 39):
            p[i] = x[i] = D(9999)
        self.assertEqual(before, r.features(p, x, 30))
        with self.assertRaises(ValueError):
            r.features(p, x, 23)

    def test_fit_uses_training_only(self):
        seen = []
        def at(i):
            seen.append(i)
            return i, i, i
        self.assertEqual(r.fit(at, 2, 36), (30, 30, 34))
        self.assertEqual(seen, list(range(26, 36)))

    def test_utc_boundaries(self):
        t = int(datetime(2024, 4, 6, tzinfo=timezone.utc).timestamp()*1000)
        for h, slot in zip((0, 6, 12, 18), ("00-06", "06-12", "12-18", "18-24")):
            labels = r.classify((0,)*3, (1,)*3, 1, t+h*r.H)
            self.assertEqual(labels[3:], ("positive", "weekend", slot))

    def test_strict_boundary_and_choice(self):
        row = dict(signal_ms=24*r.H, entry_ms=25*r.H, exit_ms=29*r.H,
                   lag="1", hold="4", z="2", side="low")
        r.timing(row, row, 0, 51*r.H)
        with self.assertRaises(ValueError):
            r.timing(row, row, 0, 50*r.H)
        with self.assertRaises(ValueError):
            r.timing(row, dict(row, z="3"), 0, 51*r.H)

    def test_mean_and_positive_quarters(self):
        items = [(1, D(12), D(4)), (1, D(0), D(4)), (2, D(0), D(4))]
        self.assertEqual(r.summarize(items), (3, 2, 1, 4, 0, -16, 1))
        with self.assertRaises(ValueError):
            r.reconcile(items, dict(n=3, gross=4, fee1=1, fee5=-16), "altered")

    def test_changed_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"events.csv"
            p.write_text("signal\n123\n")
            pin = r.sha256(p)
            self.assertEqual(r.read_csv(p, pin, "signal"), [{"signal": "123"}])
            p.write_text("signal\n999\n")
            with self.assertRaises(ValueError):
                r.read_csv(p, pin, "signal")
