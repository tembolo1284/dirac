import csv
import io
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path

from dirac_research import walk_forward as w
from dirac_research.convergence import scan
from dirac_research.history import sha256


class WalkTests(unittest.TestCase):
    def test_calendar(self):
        f = w.folds()
        self.assertEqual(len(f), 7)
        self.assertEqual(f[0], ("2023-04", "2024-04", "2024-07"))
        self.assertEqual(f[-1], ("2024-10", "2025-10", "2026-01"))
        self.assertTrue(all(a[2] == b[1] for a, b in zip(f, f[1:])))
        self.assertEqual(len(w.SYMS) + len(w.PAIRS), 21)

    def test_exit_on_boundary_is_excluded_for_both(self):
        episodes = [{"entry_ms": i*w.HOUR} for i in (0, 1, 2)]
        self.assertEqual(w.cohort(episodes, 27*w.HOUR), episodes[:1])

    def test_cached_scan_matches_original_with_offset(self):
        xs = [D(i % 9) for i in range(200)]
        xs[121] = D(70)
        def prior(i):
            return w.stats(xs[50+i-24:50+i])
        for z in w.ZS:
            got = w._scan(xs[50:], w.FIRST, 24, z, 24, "train", prior)
            self.assertEqual(got, scan(xs[50:], w.FIRST, 24, z, 24, "train"))
            self.assertGreater(got["total"], 0)

    def sample(self, spike=False, future=0, phase="train"):
        xs = [D(i % 2) for i in range(719)] + [D(future)] * 100
        if spike:
            xs[30] = D(40)
        prices = {w.FIRST+i*w.HOUR: D(100) for i in range(719)}
        log = io.StringIO()
        rows = w.grid(xs, lambda i: w.stats(xs[i-24:i]),
                      {"BTCUSDT": [prices, prices]}, "BTCUSDT", 1, phase,
                      "2023-04", "2023-05", {1: (1, 2, 4)}, csv.writer(log))
        return rows, list(csv.reader(io.StringIO(log.getvalue())))

    def test_empty_is_unscored(self):
        rows, events = self.sample()
        self.assertEqual(len(rows), 20)
        self.assertTrue(all(r["n"] == 0 and r["fee1"] is None for r in rows.values()))
        self.assertIsNone(w.choose(rows, 1))
        self.assertEqual(events, [])

    def test_next_month_cannot_change_training(self):
        self.assertEqual(self.sample(True), self.sample(True, 9000))

    def test_early_hit_retained_and_fills_delayed(self):
        rows, events = self.sample(True, phase="test")
        self.assertEqual(len(events), 1)
        t = w.FIRST + 30*w.HOUR
        self.assertEqual(list(map(int, events[0][6:9])), [t, t+w.HOUR, t+5*w.HOUR])
        for row in rows.values():
            self.assertEqual((row["n"], row["early"], row["fee1"]), (1, int(row["lag"] == 2), -4))

    def test_selection_ties_and_minimum(self):
        rows = {(1, 3, 4): dict(n=30, fee1=-2), (1, 2, 4): dict(n=30, fee1=-2),
                (1, 2, 1): dict(n=29, fee1=80), (2, 2, 4): dict(n=100, fee1=50)}
        self.assertEqual(w.choose(rows, 1), (1, 2, 4))
        rows[1, 3, 1] = dict(n=31, fee1=-2)
        self.assertEqual(w.choose(rows, 1), (1, 3, 1))

    def test_event_weighting_and_missing_fold(self):
        def pair(n, x):
            return dict(fee1=D(2)), dict(n=n, gross=x+4, fee1=x, fee5=x-16)
        r = w.summary([pair(1, 5), pair(3, -3), pair(0, 0)])
        self.assertEqual((r["selected"], r["scored"], r["positive_folds"]), (3, 2, 1))
        self.assertEqual((r["n"], r["fee1"], r["delta1"]), (4, -1, -3))
        self.assertIsNone(w.summary([])["fee1"])

    def test_changed_panel_and_existing_output_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root/"report.json"
            p.write_text("{}")
            pin = sha256(p)
            p.write_text("[]")
            with self.assertRaisesRegex(ValueError, "changed input"):
                w.load(root, pin)
            with self.assertRaises(FileExistsError):
                w.run(root, pin, root)
