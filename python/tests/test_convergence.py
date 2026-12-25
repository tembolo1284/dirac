"""Offline convergence regressions with synthetic prices only."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch

from dirac_research.convergence import HOUR, main, scan, study
from dirac_research.multi_asset import compare
if __package__:
    from .test_multi_asset import MONTH, START, fixture
else:
    from test_multi_asset import MONTH, START, fixture


def run_path(*tail, **kwargs):
    values = list(map(D, [-1, 1, -1, 1, *tail]))
    return scan(values, HOUR, lookback=4, **kwargs)


def demo(root):
    markets = {}
    for i, coin in enumerate(("btc", "eth", "sol")):
        symbol = coin.upper() + "USDT"
        p, _ = fixture(root, symbol, i + 1)
        markets[symbol] = p.rename(root / (coin + "-prices"))
    doc = compare(markets, {}, MONTH, MONTH)
    (root / "report.json").write_text(json.dumps(doc, default=str))


class ConvergenceTests(unittest.TestCase):
    def test_frozen_target_and_boundary_hit(self):
        r = run_path(3, 5, 1, 0, horizon=3)
        e, = r["episodes"]
        self.assertEqual((e["target_bps"], e["prior_std_bps"], e["z"]), (0, 1, 3))
        self.assertEqual((e["side"], e["status"]), ("high", "converged"))
        self.assertEqual((e["entry_ms"], e["end_ms"]), (5 * HOUR, 8 * HOUR))
        self.assertEqual((e["mfe_bps"], e["mae_bps"]), (3, 2))
        self.assertEqual(r["full_horizon"]["hits_by_hour"], {"1": 0, "3": 1})
        self.assertEqual(r["full_horizon"]["median_hit_hours"], 3)

    def test_low_overshoot(self):
        e, = run_path(-3, -6, -1, 1)["episodes"]
        self.assertEqual((e["side"], e["elapsed_hours"]), ("low", 3))
        self.assertEqual((e["mfe_bps"], e["mae_bps"]), (4, 3))

    def test_threshold_inclusive(self):
        self.assertEqual(run_path(2)["total"], 1)
        self.assertEqual(run_path("1.999")["total"], 0)

    def test_no_reentry_during_same_breach(self):
        r = run_path(3, 9, 27, 81, horizon=1)
        self.assertEqual((r["total"], r["timed_out"]), (1, 1))
        self.assertEqual(r["episodes"][0]["mae_bps"], 6)
        self.assertEqual(r["full_horizon"]["eligible"], 1)
        self.assertEqual(r["full_horizon"]["hits_by_hour"], {"1": 0})

    def test_no_entry_on_crossing_bar(self):
        r = run_path(3, -10, 0)
        self.assertEqual((r["total"], r["converged"]), (1, 1))

    def test_no_future_leakage(self):
        a = run_path(3, 0)["episodes"][0]
        b = run_path(3, 100, 200)["episodes"][0]
        for k in ("entry_ms", "entry_bps", "target_bps", "z", "ar1", "half_life_hours"):
            self.assertEqual(a[k], b[k])

    def test_censor_is_not_timeout(self):
        e, = run_path(3, 5, horizon=2)["episodes"]
        self.assertEqual((e["status"], e["elapsed_hours"]), ("censored_end", 1))
        self.assertEqual(run_path(3)["episodes"][0]["elapsed_hours"], 0)

    def test_quick_late_hit_outside_cohort(self):
        r = run_path(3, 0, horizon=4)
        self.assertEqual(r["converged"], 1)
        self.assertEqual(r["full_horizon"]["eligible"], 0)
        self.assertEqual(r["full_horizon"]["hits_by_hour"]["1"], 0)
        self.assertIsNone(r["full_horizon"]["median_hit_hours"])

    def test_half_life_and_flat_windows(self):
        r = scan(list(map(D, [8, 4, 2, 1, 0])), HOUR, 4)
        self.assertEqual(r["half_life_hours"]["median"], 1)
        r = scan([D(1)] * 6 + [D(50)], HOUR, 4)
        self.assertEqual((r["flat_windows"], r["total"]), (3, 0))
        self.assertEqual(r["half_life_hours"]["unavailable"], 3)

    def test_invalid_configuration(self):
        for z in ("0", "-1", "NaN", "Infinity"):
            with self.assertRaises(ValueError):
                run_path(3, threshold=D(z))
        with self.assertRaises(ValueError):
            run_path(3, horizon=0)
        with self.assertRaises(ValueError):
            scan([D(1)] * 4, HOUR, 4)

    def test_split_censors_and_restarts_lookback(self):
        xs = [D(-1), D(1)] * 372
        xs[22] = D(10)
        xs[27] = D(-10)
        with patch("dirac_research.convergence.premiums",
                   return_value=(xs, {"inputs_sha256": {}})):
            doc = study({"BTCUSDT": Path(".")}, MONTH, MONTH,
                        lookback=4, split="2024-01-02")
        parts = doc["series"]["BTCUSDT"]
        e, = parts["train"]["episodes"]
        self.assertEqual((e["status"], e["end_ms"]), ("censored_split", START + 23 * HOUR))
        self.assertEqual(parts["test"]["episodes"][0]["entry_ms"], START + 28 * HOUR)
        self.assertEqual(parts["test"]["windows"], 717)

    def test_gap_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, _ = fixture(Path(tmp), "BTCUSDT", gap=True)
            with self.assertRaisesRegex(ValueError, "incomplete hourly"):
                study({"BTCUSDT": p}, MONTH, MONTH)

    def test_three_assets_replay_and_no_clobber(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            demo(root)
            args = ["--batch03", tmp, "--z-threshold", "1.25", "--output"]
            first, second = root / "a.json", root / "b.json"
            for out in (first, second):
                main(args + [str(out)])
            data = first.read_bytes()
            self.assertEqual(data, second.read_bytes())
            doc = json.loads(data)
            self.assertFalse(doc["execution_authorized"])
            self.assertFalse(doc["trade_recommendations"])
            self.assertEqual(len(doc["series"]), 6)
            self.assertGreater(doc["series"]["BTCUSDT"]["research"]["total"], 0)
            pair = doc["series"]["BTCUSDT-ETHUSDT"]["research"]
            self.assertEqual(pair["flat_windows"], 720)
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main(args + [str(first)])
            self.assertEqual(first.read_bytes(), data)

    def test_explicit_market_and_bad_split(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            prices, _ = fixture(root, "BTCUSDT")
            args = ["--market", "BTCUSDT", str(prices), "--start", MONTH, "--end", MONTH]
            out = root / "good.json"
            main(args + ["--output", str(out)])
            r = json.loads(out.read_bytes())["series"]["BTCUSDT"]["research"]
            self.assertEqual(r["windows"], 720)
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main(args + ["--split", "2023-12-01", "--output", str(root / "bad.json")])
            self.assertFalse((root / "bad.json").exists())

    def test_stale_report_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            demo(root)
            f = root / "btc-prices" / "manifest.json"
            f.write_bytes(f.read_bytes() + b"\n")
            out = root / "bad.json"
            with redirect_stderr(io.StringIO()) as log, self.assertRaises(SystemExit):
                main(["--batch03", tmp, "--output", str(out)])
            self.assertIn("differ from Batch 03", log.getvalue())
            self.assertFalse(out.exists())
