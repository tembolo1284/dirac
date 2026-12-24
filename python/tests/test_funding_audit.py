"""Local funding archives and saved mark responses for January 2024."""

import io
import json
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from dirac_research.funding import FundingEvent
from dirac_research.funding_audit import audit, coverage, main
from dirac_research.funding_normalize import normalize_funding
from dirac_research.history import month_bounds, sha256


class FundingAuditTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.response = self.root / "api.json"
        self.start = month_bounds("2024-01")[0]
        self.rows = [[self.start + i * 28_800_000, 8, "0.0001"] for i in range(93)]
        self.rows[1][2] = "-0.0002"

    def build(self):
        path = self.root / "archives/BTCUSDT-fundingRate-2024-01.zip"
        path.parent.mkdir(exist_ok=True)
        header = "calc_time,funding_interval_hours,last_funding_rate\n"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("data.csv", header + "".join(
                f"{t},{h},{rate}\n" for t, h, rate in self.rows
            ))
        manifest = self.root / "funding-manifest.json"
        entry = dict(month="2024-01", symbol="BTCUSDT", timestamp_unit="ms",
                     path="archives/" + path.name, sha256=sha256(path))
        manifest.write_text(json.dumps(dict(
            schema="dirac-binance-funding-v1", product="linear-perpetual",
            symbol="BTCUSDT", quote_asset="USDT", entries=[entry],
            start="2024-01", end="2024-01",
        )))
        normalize_funding(manifest, self.root / "funding.csv")
        self.marks = [dict(symbol="BTCUSDT", fundingTime=t, fundingRate=rate,
                           markPrice="40000") for t, _, rate in self.rows]
        self.response.write_text(json.dumps(self.marks))

    def report(self, marked=True):
        return audit(self.root, "BTCUSDT", "2024-01", "2024-01", 8,
                     self.response if marked else None)

    def test_signed_cash(self):
        self.build()
        doc = self.report()
        self.assertEqual(doc["status"], "complete")
        self.assertEqual(Decimal(doc["gross_short_usdt_per_base"]), Decimal("360"))
        self.assertFalse(doc["execution_authorized"])

    def test_exact_zero(self):
        self.rows[1][2] = "-0.0092"
        self.build()
        doc = self.report()
        self.assertEqual(doc["status"], "complete")
        self.assertEqual(Decimal(doc["gross_short_usdt_per_base"]), 0)

    def test_five_year_grid(self):
        begin = month_bounds("2021-01")[0]
        end = month_bounds("2025-12")[1]
        events = [FundingEvent("BTCUSDT", t, 8, Decimal("0.0001"), Decimal("40000"))
                  for t in range(begin, end, 28_800_000)]
        doc = coverage(events, begin, end, 8)
        self.assertEqual(doc["expected_events"], 5478)
        self.assertEqual(Decimal(doc["gross_short_usdt_per_base"]), 21912)

    def test_changed_archive(self):
        self.build()
        with next((self.root / "archives").glob("*.zip")).open("ab") as f:
            f.write(b"changed")
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.report()

    def test_missing_first_middle_and_last(self):
        gone = [self.rows[i][0] for i in (0, 40, 92)]
        self.rows = [r for r in self.rows if r[0] not in gone]
        self.build()
        doc = self.report()
        self.assertEqual(doc["missing_slots_ms"], gone)
        self.assertFalse(doc["schedule_complete"])
        self.assertIsNone(doc["gross_short_usdt_per_base"])

    def test_no_marks(self):
        self.build()
        doc = self.report(False)
        self.assertTrue(doc["schedule_complete"])
        self.assertEqual(doc["missing_marks"], 93)
        self.assertIsNone(doc["gross_short_usdt_per_base"])

    def test_one_mark_missing(self):
        self.build()
        self.response.write_text(json.dumps(self.marks[1:]))
        doc = self.report()
        self.assertEqual(doc["missing_marks"], 1)
        self.assertIsNone(doc["gross_short_usdt_per_base"])

    def test_jitter_never_relaxes_mark_join(self):
        self.rows[0][0] += 3
        self.build()
        self.assertTrue(self.report()["schedule_complete"])
        self.marks[0]["fundingTime"] = self.start
        self.response.write_text(json.dumps(self.marks))
        with self.assertRaisesRegex(ValueError, "unmatched"):
            self.report()

    def test_duplicate_slot(self):
        self.rows[1][0] = self.start + 1
        self.build()
        with self.assertRaisesRegex(ValueError, "two events"):
            self.report()

    def test_interval_change(self):
        self.rows[0][1] = 4
        self.build()
        doc = self.report()
        self.assertEqual(doc["interval_conflicts_ms"], [self.start])
        self.assertIsNone(doc["gross_short_usdt_per_base"])

    def test_off_schedule(self):
        self.rows[2][0] += 5001
        self.build()
        with self.assertRaisesRegex(ValueError, "off schedule"):
            self.report()

    def test_bad_mark_response(self):
        self.build()
        for change in (dict(symbol="ETHUSDT"), dict(fundingRate="0"),
                       dict(markPrice="0"), dict(markPrice="NaN")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.response.write_text(json.dumps([{**self.marks[0], **change}]))
                self.report()
        self.response.write_text(json.dumps([self.marks[0]] * 2))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.report()

    def test_changed_csv(self):
        self.build()
        with (self.root / "funding.csv").open("a") as f:
            f.write("\n")
        with self.assertRaisesRegex(ValueError, "differs"):
            self.report()

    def test_cli_replay_and_no_overwrite(self):
        self.build()
        args = ["--root", str(self.root), "--symbol", "BTCUSDT", "--hours", "8",
                "--start", "2024-01", "--end", "2024-01"]
        a, b = self.root / "a.json", self.root / "b.json"
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main(args + ["--output", str(self.root / "gap.json")]), 3)
            args += ["--response", str(self.response), "--output"]
            for path in (a, b):
                self.assertEqual(main(args + [str(path)]), 0)
            with self.assertRaises(SystemExit) as exc:
                main(args + [str(a)])
            self.assertEqual(exc.exception.code, 1)
        self.assertEqual(a.read_bytes(), b.read_bytes())
