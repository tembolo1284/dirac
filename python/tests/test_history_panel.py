import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from dirac_research.history import month_bounds, months
from dirac_research.history_panel import END, START, build

H = 3600000


def fixture(url, path, limit, *, gap=False, duplicate=False):
    name = path.name.removesuffix(".CHECKSUM")
    month = name[-11:-4]
    start, end = month_bounds(month)
    spot = "/spot/" in url
    scale = 1000 if spot and month >= "2025-01" else 1
    price = 100 if spot else 101
    rows = []
    for t in range(start, end, H):
        if gap and spot and t == start:
            continue
        rows.append(f"{t*scale},100,102,99,{price},1,{(t+H)*scale-1},1,1,1,1,0\n")
    if duplicate:
        rows.insert(1, rows[0])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo(name[:-4] + ".csv"), "".join(rows))
    raw = buf.getvalue()
    if path.name.endswith(".CHECKSUM"):
        path.write_text(hashlib.sha256(raw).hexdigest() + "  " + name)
    else:
        path.write_bytes(raw)


class PanelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch("dirac_research.history_panel.time.sleep"))
        self.get = self.enterContext(patch("dirac_research.history_panel.fetch", side_effect=fixture))

    def panel(self, online=True, first="2025-01"):
        return build(self.root, online, first, "2025-01")

    def test_scope(self):
        self.assertEqual(len(months(START, END)), 60)
        self.assertEqual((month_bounds(END)[1] - month_bounds(START)[0]) // H, 43824)

    def test_transition_and_replay(self):
        one, ok = self.panel(True, "2024-12")
        self.assertTrue(ok)
        self.assertEqual(self.get.call_count, 24)
        two, ok = self.panel(False, "2024-12")
        self.assertTrue(ok)
        self.assertNotEqual(one, two)
        self.assertEqual(self.get.call_count, 24)
        for f in ("coverage.json", "report.json"):
            self.assertEqual((one / f).read_bytes(), (two / f).read_bytes())
        report = json.loads((one / "report.json").read_bytes())
        self.assertEqual(len(report["assets"]), 3)
        self.assertEqual(len(report["premium_differences"]), 3)
        self.assertEqual(report["assets"]["BTCUSDT"]["premium"]["count"], 1488)

    def test_offline_miss(self):
        with self.assertRaisesRegex(ValueError, "offline cache miss"):
            self.panel(False)
        self.get.assert_not_called()

    def test_stop_and_resume(self):
        def interrupt(url, path, limit):
            if self.get.call_count == 4:
                raise HTTPError(url, 451, "blocked", {}, None)
            fixture(url, path, limit)

        self.get.side_effect = interrupt
        with self.assertRaisesRegex(ValueError, "HTTP 451"):
            self.panel()
        self.assertEqual(self.get.call_count, 4)
        self.assertFalse(list(self.root.glob("run.*/report.json")))
        self.get.reset_mock(side_effect=True)
        self.get.side_effect = fixture
        self.assertTrue(self.panel()[1])
        self.assertEqual(self.get.call_count, 10)

    def test_bad_cache_preserves_run(self):
        run, _ = self.panel()
        cached = next((self.root / "cache").rglob("*.zip"))
        cached.write_bytes(b"broken")
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.panel()
        self.assertEqual(self.get.call_count, 12)
        self.assertTrue((run / "report.json").is_file())

    def test_bad_download(self):
        def wrong(url, path, limit):
            fixture(url, path, limit)
            if path.suffix == ".zip":
                path.write_bytes(b"truncated")

        self.get.side_effect = wrong
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.panel()
        self.assertEqual(self.get.call_count, 2)
        self.assertFalse(list((self.root / "cache").rglob("*.zip")))

    def test_gap(self):
        self.get.side_effect = lambda *args: fixture(*args, gap=True)
        run, ok = self.panel()
        self.assertFalse(ok)
        self.assertFalse((run / "report.json").exists())
        doc = json.loads((run / "coverage.json").read_bytes())
        self.assertEqual(doc["assets"]["ETHUSDT"]["totals"]["perpetual_only"], 1)

    def test_duplicate(self):
        self.get.side_effect = lambda *args: fixture(*args, duplicate=True)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.panel()
        self.assertFalse(list((self.root / "cache").rglob("*.zip")))

class QuarantineTests(unittest.TestCase):
    def test_specific_close_and_replay(self):
        from dirac_research.history import archive_candles

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "case.zip"
            entry = dict(symbol="BTCUSDT", market="spot", interval="1h",
                         month="2021-02", timestamp_unit="ms")
            first = "1613012400000,100,100,100,100,0,1613014854773,0,0,0,0,0\n"
            last = "1613019600000,100,102,99,101,1,1613023199999,1,1,1,1,0\n"

            def write(data):
                with zipfile.ZipFile(path, "w") as z:
                    z.writestr("case.csv", data)

            write(first + last)
            with self.assertRaises(ValueError):
                list(archive_candles(path, entry))
            rejected = []
            bars = list(archive_candles(path, entry, quarantine=rejected))
            self.assertEqual([r.open_time_ms for r in bars], [1613019600000])
            self.assertEqual(rejected[0]["close_ms"], 1613014854773)
            self.assertEqual(list(archive_candles(path, dict(entry, quarantined=rejected))), bars)
            with self.assertRaises(ValueError):
                list(archive_candles(path, dict(entry, quarantined=[])))
            for bad in (first * 2, first.replace("4773", "4774")):
                write(bad + last)
                with self.assertRaises(ValueError):
                    list(archive_candles(path, entry, quarantine=[]))

    def test_windows_do_not_bridge_gaps(self):
        from dirac_research.history_panel import windows

        def different(url, path, limit):
            fixture(url, path, limit, gap="BTCUSDT-1h-2024-02" in url)

        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()), \
             patch("dirac_research.history_panel.time.sleep"), \
             patch("dirac_research.history_panel.fetch", side_effect=different):
            run, ok = build(Path(tmp), True, "2024-01", "2024-03")
            self.assertFalse(ok)
            windows(run)
            self.assertFalse((run / "report.json").exists())
            info = json.loads((run / "windows.json").read_bytes())
            self.assertEqual(info["excluded_months"], ["2024-02"])
            self.assertEqual([(r["start"], r["end"]) for r in info["reports"]],
                             [("2024-01", "2024-01"), ("2024-03", "2024-03")])
