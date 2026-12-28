import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from dirac_research import universe as u
from dirac_research.convergence import study
from dirac_research.history import SYMBOLS
from test_history_panel import fixture
from test_funding_panel import sample

ADA, XRP, LINK = "ADAUSDT", "XRPUSDT", "LINKUSDT"


class UniverseTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(u.time, "sleep"))
        self.fetch = self.enterContext(patch.object(u.hp, "fetch", side_effect=self.download))

    def download(self, url, path, limit):
        if "fundingRate" in url:
            sample(url, path, limit)
        else:
            fixture(url, path, limit, gap="ADAUSDT-1h-2024-12" in url)

    def build(self, symbols=(ADA,), online=True, start="2025-01"):
        return u.build(self.root, symbols, start, "2025-01", None, None, None, online)

    def test_original_scope(self):
        self.assertEqual(SYMBOLS, ("BTCUSDT", "ETHUSDT", "SOLUSDT"))
        self.assertEqual(u.RESEARCH_SYMBOLS, SYMBOLS + (ADA, XRP, LINK))
        for names in [(), (ADA, ADA), ("OTHER",), SYMBOLS]:
            with self.assertRaises(ValueError):
                self.build(names)
        self.fetch.assert_not_called()

    def test_gap_is_local(self):
        first, ready = self.build([ADA, XRP, LINK], True, "2024-12")
        self.assertTrue(ready)
        doc = u.read(first / "report.json")
        self.assertEqual(doc["eligible"][ADA]["prices"], [["2025-01", "2025-01"]])
        self.assertEqual(doc["eligible"]["LINKUSDT-XRPUSDT"]["prices"],
                         [["2024-12", "2025-01"]])
        self.assertEqual(len(doc["eligible"]), 6)
        self.assertEqual(doc["assets"][ADA]["2025-01"]["funding"]["missing_marks"], 93)
        self.fetch.reset_mock()
        again, _ = self.build([LINK, XRP, ADA], False, "2024-12")
        self.fetch.assert_not_called()
        self.assertEqual((first/"report.json").read_bytes(), (again/"report.json").read_bytes())

    def test_six_assets_and_convergence(self):
        with patch.object(u.hp, "fetch", side_effect=fixture):
            a, _ = u.hp.build(self.root/"a", True, "2025-01", "2025-01")
        av = u.read(a/"coverage.json")
        b = self.root/"b"
        assets = {}
        for s in SYMBOLS:
            with patch.object(u.fp, "fetch", side_effect=sample):
                e, _ = u.fp.collect(b/"cache", s, "2025-01", True)
            _, assets[s] = u.fp.bundle(b/"cache", b/"all"/s, s, [e], [])
        u.hp.save(b/"report.json", dict(schema="dirac-funding-panel-v1", assets=assets,
                  price_sha256={"coverage.json": u.sha256(a/"coverage.json")}))
        args = (self.root, u.RESEARCH_SYMBOLS, "2025-01", "2025-01", a, b, u.sha256(b/"report.json"))
        out, ok = u.build(*args, True)
        self.assertTrue(ok)
        self.assertEqual(self.fetch.call_count, 18)
        folder = out/"windows"/"2025-01_2025-01"
        doc = u.read(folder/"report.json")
        self.assertEqual(len(doc["premium_differences"]), 15)
        prices = {s: folder/(s[:-4].lower()+"-prices") for s in u.RESEARCH_SYMBOLS}
        result = study(prices, "2025-01", "2025-01", expected=doc["assets"])
        self.assertEqual(len(result["series"]), 21)
        self.assertFalse(result["execution_authorized"])
        self.assertEqual(len(av["assets"]), 3)
        (a/"coverage.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "changed input"):
            u.build(*args)

    def test_network_refusal(self):
        self.fetch.side_effect = HTTPError("test", 451, "stop", {}, None)
        with self.assertRaisesRegex(ValueError, "451"):
            self.build()
        self.assertEqual(self.fetch.call_count, 1)

    def test_corrupt_cache(self):
        self.build()
        next((self.root/"cache").rglob("*.zip")).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.build(online=False)

    def test_off_grid(self):
        with patch.object(u, "archive_candles", side_effect=u.OffGridClose("test")):
            out, ok = self.build()
        self.assertFalse(ok)
        row = u.read(out/"report.json")["assets"][ADA]["2025-01"]
        self.assertIsNone(row["paired"])
        self.assertFalse(row["prices_ok"])

    def test_variable_funding(self):
        table = {ADA: {"2025-01": dict(prices_ok=True, funding=dict(fixed_8h=False))}}
        self.assertEqual(u.periods(table, [ADA], ["2025-01"], True), [])
        self.assertEqual(u.periods(table, [ADA], ["2025-01"], False), [["2025-01"]])

    def test_offline_miss(self):
        with self.assertRaisesRegex(ValueError, "offline cache miss"):
            self.build(online=False)
        self.fetch.assert_not_called()
