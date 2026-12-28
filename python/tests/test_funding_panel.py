import hashlib
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from zipfile import ZipFile, ZipInfo

from dirac_research import funding_panel as fp, history_panel as hp
from dirac_research.funding import FundingEvent
from test_history_panel import fixture


def sample(url, path, limit):
    name = path.name.removesuffix(".CHECKSUM")
    start, end = fp.month_bounds(name[-11:-4])
    varied = name.startswith("SOLUSDT-fundingRate-2022-11")
    step = 4 if varied else 8
    rows = ["calc_time,funding_interval_hours,last_funding_rate"]
    for t in range(start, end, step * fp.H):
        rows.append(f"{t+3},{step},0.0001")
    buf = io.BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr(ZipInfo(name[:-4]+".csv"), "\n".join(rows)+"\n")
    raw = buf.getvalue()
    if path.suffix == ".CHECKSUM":
        path.write_text(hashlib.sha256(raw).hexdigest()+"  "+name)
    else:
        path.write_bytes(raw)


class FundingPanelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(fp.time, "sleep"))
        self.get = self.enterContext(patch.object(fp, "fetch", side_effect=sample))

    def collect(self, online=True):
        return fp.collect(self.root, "BTCUSDT", "2024-01", online)[0]

    def test_offline(self):
        with self.assertRaisesRegex(ValueError, "cache miss"):
            self.collect(False)
        self.get.assert_not_called()
        self.assertEqual(self.collect(), self.collect(False))
        self.assertEqual(self.get.call_count, 2)

    def test_denied(self):
        self.get.side_effect = HTTPError("test", 451, "denied", {}, None)
        with self.assertRaises(HTTPError):
            self.collect()
        self.assertEqual(self.get.call_count, 1)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_cache_corruption(self):
        self.collect()
        next(self.root.rglob("*.zip")).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.collect()
        self.assertEqual(self.get.call_count, 2)

    def test_slots(self):
        t = fp.month_bounds("2022-11")[0]
        def event(h, step=8, ms=0):
            return FundingEvent("SOLUSDT", t + h * fp.H + ms, step, Decimal("0.0001"))
        def check(*events):
            return fp.check_month(events, "2022-11")
        self.assertFalse(check(event(0))["fixed_8h"])
        self.assertEqual(check(event(0), event(4, 4))["extra_slots_ms"], [t + 4*fp.H])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            check(event(0), event(0, ms=1))
        with self.assertRaisesRegex(ValueError, "invalid"):
            check(event(0, ms=5001))

    def test_marks(self):
        entry = self.collect()
        t = fp.month_bounds("2024-01")[0]
        row = dict(symbol="BTCUSDT", fundingTime=t+3, fundingRate="0.0001", markPrice="100")
        def make(name, mark):
            return fp.bundle(self.root, self.root/name, "BTCUSDT", [entry], [mark])
        events, stats = make("ok", row)
        self.assertEqual(events[0].payment_mark, 100)
        self.assertEqual(stats["missing_marks"], 92)
        for key, value in [("fundingTime", t), ("symbol", "ETHUSDT"), ("fundingRate", "0")]:
            with self.assertRaises(ValueError):
                make(key, {**row, key: value})

    def test_windows_and_replay(self):
        with patch.object(hp, "fetch", side_effect=fixture):
            panel, _ = hp.build(self.root/"prices", True, "2022-10", "2022-12")
            hp.windows(panel)
        with patch.object(fp, "START", "2022-10"), patch.object(fp, "END", "2022-12"):
            a = fp.build(self.root, panel, True)
            self.get.reset_mock()
            b = fp.build(self.root, panel)
            self.get.assert_not_called()
            self.assertEqual((a/"report.json").read_bytes(), (b/"report.json").read_bytes())
            doc = fp.read(a/"report.json")
            self.assertEqual(doc["held_months"], ["2022-11"])
            self.assertEqual([(w["start"], w["end"]) for w in doc["windows"]],
                             [("2022-10", "2022-10"), ("2022-12", "2022-12")])
            window = fp.read(a/"windows/2022-10_2022-10/report.json")
            audit = window["assets"]["SOLUSDT"]["funding"]
            self.assertTrue(audit["schedule_complete"])
            self.assertEqual(audit["missing_marks"], 93)
            self.assertIsNone(audit["gross_short_usdt_per_base"])
            next(panel.glob("windows/*/report.json")).write_text("{}")
            with self.assertRaisesRegex(ValueError, "price report mismatch"):
                fp.build(self.root, panel)
