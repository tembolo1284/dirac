"""Synthetic local archives for the history audit. No downloads."""

import contextlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from dirac_research.history import INTERVAL_MS, month_bounds, months, sha256
from dirac_research.history_audit import audit, main
from dirac_research.history_normalize import normalize
from dirac_research.history_study import study


def sample(root, start="2024-01", end="2024-01", *, skip=(),
           symbol="BTCUSDT", interval="1h"):
    entries = []
    step = INTERVAL_MS[interval]
    for market, source in (("spot", "spot"), ("perpetual", "futures/um")):
        price = 100 if market == "spot" else 101
        for month in months(start, end):
            begin, stop = month_bounds(month)
            factor = 1000 if market == "spot" and month >= "2025-01" else 1
            name = f"{symbol}-{interval}-{month}.zip"
            relative = Path("archives") / market / name
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
                with archive.open(path.stem + ".csv", "w") as out:
                    for t in range(begin, stop, step):
                        if (market, t) in skip:
                            continue
                        row = (f"{t*factor},100,105,90,{price},10,"
                               f"{(t+step)*factor-1},1000,5,4,400,0\n")
                        out.write(row.encode())
            entries.append(dict(
                market=market, month=month, symbol=symbol, interval=interval,
                timestamp_unit="us" if factor == 1000 else "ms",
                path=relative.as_posix(), sha256=sha256(path),
                url=f"https://data.binance.vision/data/{source}/monthly/klines/"
                    f"{symbol}/{interval}/{name}",
            ))
    manifest = root / "manifest.json"
    manifest.write_text(json.dumps(dict(
        schema="dirac-binance-klines-v1", symbol=symbol, quote_asset="USDT",
        interval=interval, start=start, end=end, entries=entries,
    )), encoding="utf-8")
    for market in ("spot", "perpetual"):
        normalize(manifest, market, root / f"{market}.csv")


class AuditTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manifest = self.root / "manifest.json"
        self.spot = self.root / "spot.csv"
        self.begin, self.end = month_bounds("2024-01")
        self.hour = INTERVAL_MS["1h"]

    def run_audit(self):
        return audit(self.root, "BTCUSDT", "1h", "2024-01", "2024-01")

    def cli(self, filename):
        args = ["--root", str(self.root), "--symbol", "BTCUSDT", "--interval", "1h",
                "--start", "2024-01", "--end", "2024-01",
                "--output", str(self.root / filename)]
        with contextlib.redirect_stdout(io.StringIO()):
            return main(args)

    def test_exact_replay_and_no_clobber(self):
        sample(self.root)
        for name in ("a.json", "b.json"):
            self.assertEqual(self.cli(name), 0)
        content = (self.root / "a.json").read_bytes()
        self.assertEqual(content, (self.root / "b.json").read_bytes())
        doc = json.loads(content)
        self.assertEqual(doc["totals"]["paired"], 744)
        self.assertIsNone(doc["first_unpaired_open_ms"])
        self.assertFalse(doc["execution_authorized"])
        self.assertEqual(doc["inputs_sha256"]["spot.csv"], sha256(self.spot))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
            self.cli("a.json")
        self.assertEqual(exc.exception.code, 1)
        self.assertEqual(content, (self.root / "a.json").read_bytes())

    def test_missing_both_edges_and_each_leg(self):
        skip = {(m, t) for m in ("spot", "perpetual")
                for t in (self.begin, self.end - self.hour)}
        skip.add(("spot", self.begin + 2 * self.hour))
        skip.add(("perpetual", self.begin + 3 * self.hour))
        sample(self.root, skip=skip)
        self.assertEqual(self.cli("gap.json"), 3)
        doc = json.loads((self.root / "gap.json").read_bytes())
        self.assertEqual(doc["status"], "incomplete")
        self.assertEqual(doc["totals"], dict(
            expected=744, paired=740, neither=2, spot_only=1, perpetual_only=1,
        ))
        self.assertEqual(doc["first_unpaired_open_ms"], self.begin)
        self.assertEqual(doc["last_unpaired_open_ms"], self.end - self.hour)
        self.assertEqual(doc["longest_unpaired_slots"], 2)

    def test_calendar_finds_silent_edge_loss(self):
        skip = {(m, t) for m in ("spot", "perpetual")
                for t in (self.begin, self.end - self.hour)}
        sample(self.root, skip=skip)
        baseline = study(self.spot, self.root / "perpetual.csv", self.root / "premium.csv")
        self.assertEqual(baseline["matched_gap_slots"], 0)
        self.assertEqual(baseline["unmatched_spot_rows"], 0)
        self.assertEqual(baseline["unmatched_perpetual_rows"], 0)
        doc = self.run_audit()
        self.assertEqual(doc["totals"]["paired"], 742)
        self.assertEqual(doc["totals"]["neither"], 2)
        self.assertEqual(doc["status"], "incomplete")

    def test_cross_year_gap_preserves_units_and_run_length(self):
        jan = month_bounds("2025-01")[0]
        sample(self.root, "2024-12", "2025-01", symbol="ETHUSDT",
               skip={("spot", jan - self.hour), ("perpetual", jan)})
        doc = audit(self.root, "ETHUSDT", "1h", "2024-12", "2025-01")
        self.assertEqual(doc["longest_unpaired_slots"], 2)
        self.assertEqual([m["paired"] for m in doc["months"]], [743, 743])

    def test_leap_month(self):
        sample(self.root, "2024-02", "2024-02", symbol="SOLUSDT", interval="1d")
        doc = audit(self.root, "SOLUSDT", "1d", "2024-02", "2024-02")
        self.assertEqual(doc["totals"]["paired"], 29)

    def test_changed_csv_fails_without_publishing(self):
        sample(self.root)
        self.spot.write_text(self.spot.read_text().replace(",10,5", ",11,5", 1))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
            self.cli("invalid.json")
        self.assertEqual(exc.exception.code, 1)
        self.assertFalse((self.root / "invalid.json").exists())

    def test_truncated_and_extra_csv(self):
        sample(self.root)
        rows = self.spot.read_text().splitlines(keepends=True)
        self.spot.write_text("".join(rows[:-1]))
        with self.assertRaisesRegex(ValueError, "differs"):
            self.run_audit()
        extra = rows[-1].split(",")
        extra[2:4] = [str(self.end), str(self.end + self.hour)]
        self.spot.write_text("".join(rows) + ",".join(extra))
        with self.assertRaisesRegex(ValueError, "extra normalized"):
            self.run_audit()

    def test_wrong_requested_history(self):
        sample(self.root)
        for symbol, interval, end in (("ETHUSDT", "1h", "2024-01"),
                                      ("BTCUSDT", "1d", "2024-01"),
                                      ("BTCUSDT", "1h", "2024-02")):
            with self.subTest(symbol=symbol, interval=interval, end=end):
                with self.assertRaisesRegex(ValueError, "requested history"):
                    audit(self.root, symbol, interval, "2024-01", end)

    def test_wrong_market_path_url_units_and_duplicate(self):
        sample(self.root)
        raw = self.manifest.read_bytes()
        for field, value in (("market", "perpetual"), ("path", "../else.zip"),
                             ("url", "other"), ("timestamp_unit", "us")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                doc = json.loads(raw)
                doc["entries"][0][field] = value
                self.manifest.write_text(json.dumps(doc))
                self.run_audit()
        doc = json.loads(raw)
        doc["entries"][1] = doc["entries"][0]
        self.manifest.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, "duplicate archive"):
            self.run_audit()

    def test_missing_archive_entry(self):
        sample(self.root)
        doc = json.loads(self.manifest.read_bytes())
        doc["entries"].pop()
        self.manifest.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, "two archives per month"):
            self.run_audit()

    def test_duplicate_json_key(self):
        sample(self.root)
        self.manifest.write_text('{"symbol":"BTCUSDT",' + self.manifest.read_text()[1:])
        with self.assertRaisesRegex(ValueError, "duplicate manifest key"):
            self.run_audit()

    def test_changed_archive(self):
        sample(self.root)
        entry = json.loads(self.manifest.read_bytes())["entries"][0]
        with (self.root / entry["path"]).open("ab") as out:
            out.write(b"change")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            self.run_audit()

    def test_same_file_for_both_legs(self):
        sample(self.root)
        first, second = json.loads(self.manifest.read_bytes())["entries"]
        other = self.root / second["path"]
        other.unlink()
        other.hardlink_to(self.root / first["path"])
        with self.assertRaisesRegex(ValueError, "same archive"):
            self.run_audit()
