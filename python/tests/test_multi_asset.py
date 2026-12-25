"""Synthetic January data. Exercise both real manifest writers offline."""

import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch

from dirac_research.funding_download import download_funding
from dirac_research.funding_normalize import normalize_funding
from dirac_research.history import SYMBOLS, month_bounds
from dirac_research.history_download import download
from dirac_research.history_normalize import normalize
from dirac_research.multi_asset import compare, main, stats

MONTH = "2024-01"
START = month_bounds(MONTH)[0]


def fixture(root, symbol, offset=1, gap=False):
    prices, funds = root / symbol, root / (symbol + "-funding")

    def fetch(url, path, limit):
        name = path.name.removesuffix(".CHECKSUM")
        if "fundingRate" in url:
            rows = ["calc_time,funding_interval_hours,last_funding_rate"]
            for i in range(93):
                rate = "-0.0001" if i % 3 == 2 else "0.0002"
                rows.append(f"{START + i * 28800000},8,{rate}")
        else:
            rows = []
            for i in range(int(gap), 744):
                t = START + i * 3600000
                bps = offset + i % 5 - 2 if "/futures/" in url else 0
                close = D(100) + D(bps) / 100
                rows.append(f"{t},100,101,99,{close},1,{t+3599999},1,1,1,1,0")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(zipfile.ZipInfo("sample.csv"), "\n".join(rows) + "\n")
        raw = buf.getvalue()
        path.parent.mkdir(parents=True, exist_ok=True)
        if url.endswith(".CHECKSUM"):
            path.write_text(hashlib.sha256(raw).hexdigest() + "  " + name)
        else:
            path.write_bytes(raw)

    with patch("dirac_research.history_download.fetch", fetch), \
         patch("dirac_research.funding_download.fetch", fetch), \
         redirect_stdout(io.StringIO()):
        download(symbol, "1h", MONTH, MONTH, prices)
        download_funding(symbol, MONTH, MONTH, funds)
    for m in ("spot", "perpetual"):
        normalize(prices / "manifest.json", m, prices / (m + ".csv"))
    normalize_funding(funds / "funding-manifest.json", funds / "funding.csv")
    return prices, funds


class MultiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_halving(self):
        s = stats(list(map(D, [8, 4, 2, 1])))
        self.assertEqual(s["ar1"], D("0.5"))
        self.assertEqual(s["half_life_steps"], 1)
        self.assertEqual(s["median_bps"], 3)

    def test_flat_and_nondecaying(self):
        for xs in ([5, 5, 5], [1, 2, 3], [0, 1, 0, 1], [1, 2, 4]):
            self.assertIsNone(stats(list(map(D, xs)))["half_life_steps"])

    def test_percentiles(self):
        s = stats(list(map(D, range(1, 101))))
        self.assertEqual((s["p05_bps"], s["p95_bps"]), (5, 95))
        self.assertEqual(s["mean_bps"], D("50.5"))

    def test_missing_manifest_preserves_prices(self):
        prices, funds = fixture(self.root, "BTCUSDT")
        (funds / "funding-manifest.json").unlink()
        r = compare({"BTCUSDT": prices}, {"BTCUSDT": (funds, 8)}, MONTH, MONTH)
        btc = r["assets"]["BTCUSDT"]
        self.assertEqual(btc["premium"]["count"], 744)
        self.assertEqual(btc["funding"]["status"], "missing_manifest")
        self.assertNotIn("rates_per_event", btc["funding"])

    def test_corrupt_manifest_fails(self):
        prices, funds = fixture(self.root, "BTCUSDT")
        (funds / "funding-manifest.json").write_text("{")
        with self.assertRaises(ValueError):
            compare({"BTCUSDT": prices}, {"BTCUSDT": (funds, 8)}, MONTH, MONTH)

    def test_no_silent_calendar_truncation(self):
        prices, _ = fixture(self.root, "SOLUSDT", gap=True)
        with self.assertRaisesRegex(ValueError, "incomplete hourly"):
            compare({"SOLUSDT": prices}, {}, MONTH, MONTH)

    def test_wrong_schedule(self):
        prices, funds = fixture(self.root, "ETHUSDT")
        r = compare({"ETHUSDT": prices}, {"ETHUSDT": (funds, 4)}, MONTH, MONTH)
        f = r["assets"]["ETHUSDT"]["funding"]
        self.assertFalse(f["schedule_complete"])
        self.assertNotIn("rates_per_event", f)

    def test_bad_checksum_publishes_no_manifest(self):
        def corrupt(url, path, limit):
            path.parent.mkdir(parents=True, exist_ok=True)
            if url.endswith(".CHECKSUM"):
                path.write_text("0" * 64 + "  " + path.name.removesuffix(".CHECKSUM"))
            else:
                path.write_bytes(b"wrong archive")
        with patch("dirac_research.funding_download.fetch", corrupt):
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                download_funding("BTCUSDT", MONTH, MONTH, self.root)
        self.assertFalse((self.root / "funding-manifest.json").exists())

    def test_exact_marks(self):
        p, f = fixture(self.root, "BTCUSDT")
        rows = [dict(symbol="BTCUSDT", fundingTime=START + i * 28800000,
                     fundingRate="-0.0001" if i % 3 == 2 else "0.0002",
                     markPrice="100") for i in range(93)]
        (f / "funding-api.json").write_text(json.dumps(rows))
        doc = compare({"BTCUSDT": p}, {"BTCUSDT": (f, 8)}, MONTH, MONTH)
        result = doc["assets"]["BTCUSDT"]["funding"]
        self.assertEqual(result["status"], "complete")
        self.assertEqual(D(result["gross_short_usdt_per_base"]), D("0.93"))

    def test_mismatched_selection(self):
        with self.assertRaisesRegex(ValueError, "symbol selection"):
            compare({"BTCUSDT": self.root}, {"ETHUSDT": (self.root, 8)}, MONTH, MONTH)

    def test_duplicate_symbol(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["--market", "BTCUSDT", "a", "--market", "BTCUSDT", "b",
                  "--start", MONTH, "--end", MONTH, "--output", str(self.root / "bad")])

    def test_three_assets_and_replay(self):
        args = ["--start", MONTH, "--end", MONTH]
        for i, symbol in enumerate(SYMBOLS):
            p, f = fixture(self.root, symbol, i + 1)
            args += ["--market", symbol, str(p)]
            if i < 2:
                args += ["--funding", symbol, str(f), "8"]
        first, second = self.root / "a.json", self.root / "b.json"
        for path in (first, second):
            main(args + ["--output", str(path)])
        self.assertEqual(first.read_bytes(), second.read_bytes())
        doc = json.loads(first.read_bytes())
        self.assertFalse(doc["execution_authorized"])
        self.assertEqual(len(doc["premium_differences"]), 3)
        delta = doc["premium_differences"]["BTCUSDT-ETHUSDT"]
        self.assertEqual(D(delta["mean_bps"]), -1)
        self.assertIsNone(delta["half_life_steps"])
        f = doc["assets"]["BTCUSDT"]["funding"]
        self.assertEqual(f["rates_per_event"]["count"], 93)
        self.assertEqual(D(f["rates_per_event"]["mean_bps"]), 1)
        self.assertIsNone(f["gross_short_usdt_per_base"])
        self.assertEqual(doc["assets"]["SOLUSDT"]["funding"]["status"], "not_requested")
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(args + ["--output", str(first)])
