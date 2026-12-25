"""Synthetic delayed price and cost checks."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from decimal import Decimal as D
from pathlib import Path

from dirac_research.convergence import HOUR, main as converge
from dirac_research.markouts import main, measure, point, summarize
if __package__:
    from .test_convergence import demo
else:
    from test_convergence import demo


def book(s, p, x, y):
    return ({HOUR: D(s), 2*HOUR: D(x)}, {HOUR: D(p), 2*HOUR: D(y)})


class MarkoutTests(unittest.TestCase):
    def setUp(self):
        self.books = {"A": book(100, 102, 110, 111), "B": book(200, 200, 220, 222)}
        self.signal = dict(entry_ms=0, side="high", status="converged", end_ms=HOUR)

    def test_leg_pnl_and_cost(self):
        p = point(self.books, "A", "high", HOUR, 2*HOUR)
        self.assertEqual(p["gross_bps"], D(100))
        self.assertEqual(p["turnover"], D("4.23"))
        self.assertEqual(summarize([p])["after_cost"]["5"]["mean_bps"], D("78.85"))

    def test_reverse_and_pair(self):
        for side, expected in (("high", 100), ("low", -100)):
            p = point(self.books, "A-B", side, HOUR, 2*HOUR)
            self.assertEqual(p["gross_bps"], expected)
            self.assertEqual(p["turnover"], D("4.22"))

    def test_flat_prices_cost_four_fills(self):
        p = point({"A": book(50, 50, 50, 50)}, "A", "low", HOUR, 2*HOUR)
        self.assertEqual(summarize([p])["after_cost"]["1"]["mean_bps"], -4)

    def test_break_even_and_strict_positive(self):
        r = summarize([dict(gross_bps=D(4), turnover=D(4)), dict(gross_bps=D(16), turnover=D(6))])
        self.assertEqual(r["break_even_bps_per_fill"], 2)
        self.assertEqual(r["after_cost"]["1"]["positive"], 1)

    def test_delayed_open_even_if_target_already_hit(self):
        r = measure(self.books, "A", [self.signal], 3*HOUR, 1, 1)
        self.assertEqual(r["early_hits"], 1)
        self.assertEqual(r["observations"][0]["entry_ms"], HOUR)
        self.assertEqual(r["by_hour"]["1"]["mean_gross_bps"], 100)

    def test_no_split_leakage_or_shorter_cohort(self):
        r = measure(self.books, "A", [self.signal], 3*HOUR, 1, 2)
        self.assertEqual((r["eligible"], r["excluded"]), (0, 1))
        self.assertEqual(r["by_hour"], {"1": None, "2": None})

    def test_invalid_lag(self):
        for lag in (0, -1, True):
            with self.assertRaises(ValueError):
                measure(self.books, "A", [], 3*HOUR, lag, 1)

    def test_replay_and_refusals(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            root = Path(tmp)
            demo(root)
            report = root / "b04.json"
            converge(["--batch03", tmp, "--z-threshold", "1.25", "--split", "2024-01-16",
                      "--output", str(report)])
            args = ["--batch03", tmp, "--report", str(report), "--output"]
            for name in ("one", "two"):
                main(args + [str(root / name)])
            data = (root / "one").read_bytes()
            self.assertEqual(data, (root / "two").read_bytes())
            doc = json.loads(data)
            self.assertFalse(doc["execution_authorized"])
            self.assertEqual(len(doc["series"]), 6)
            for row in doc["series"]["BTCUSDT"].values():
                self.assertGreater(row["eligible"], 0)
                self.assertEqual(D(row["by_hour"]["24"]["after_cost"]["1"]["mean_bps"]), -4)
            with self.assertRaises(SystemExit):
                main(args + [str(root / "one")])
            self.assertEqual(data, (root / "one").read_bytes())
            original = report.read_bytes()
            altered = json.loads(original)
            altered["series"]["BTCUSDT"]["train"]["total"] += 1
            report.write_text(json.dumps(altered))
            with self.assertRaises(SystemExit):
                main(args + [str(root / "bad")])
            report.write_bytes(original)
            path = root / "btc-prices/manifest.json"
            path.write_bytes(path.read_bytes() + b"\n")
            with self.assertRaises(SystemExit):
                main(args + [str(root / "bad")])
            self.assertFalse((root / "bad").exists())
