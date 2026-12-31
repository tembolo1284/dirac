import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from dirac_research import coinbase_archive as c

RAW = b'[[1609110000,1,2,1.00,2,0.0420]]\n'


class ArchiveTests(unittest.TestCase):
    def test_history(self):
        spans = c.windows()
        self.assertEqual((len(spans), spans[0][0], spans[-1][1]),
                         (183, 1609110000000, 1766628000000))
        self.assertEqual(len(c.w.hours(c.w.calendar("history"))), 781)
        self.assertTrue(all(0 < b-a <= 240*c.w.H for a, b in spans))
        self.assertEqual([b for a, b in spans[:-1]], [a for a, b in spans[1:]])
        self.assertEqual(c.query(*spans[0]), "/products/BTC-USD/candles?granularity=3600"
                         "&start=2020-12-27T23:00:00Z&end=2021-01-06T23:00:00Z")
        with patch.object(c, "PLAN", "0"*64), self.assertRaises(ValueError):
            c.windows()

    @patch.object(c, "windows", return_value=[(1, 2), (2, 3)])
    @patch.object(c, "download", side_effect=[RAW, TimeoutError(), b"[]"])
    def test_resume_replay_and_damage(self, get, spans):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(TimeoutError):
                c.archive(root, True)
            with self.assertRaises(ValueError):
                c.archive(root)
            data = c.archive(root, True)
            self.assertEqual([p["rows"] for p in json.loads(data)["pages"]], [1, 0])
            self.assertEqual(data, c.archive(root))
            body = root / "1/body.json"
            self.assertEqual(body.read_bytes(), RAW)
            body.write_bytes(RAW + b" ")
            with self.assertRaises(ValueError):
                c.archive(root, True)
            body.write_bytes(RAW)
            (root / "inventory.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                c.archive(root)
            body.unlink()
            with self.assertRaises(FileNotFoundError):
                c.archive(root, True)
            self.assertEqual(get.call_count, 3)

    def test_invalid(self):
        for bad in (b"{}", b"[", b"[[1,2]]", b"[[1,1,1,1,1,NaN]]", b"x"*(c.LIMIT+1)):
            with self.assertRaises(ValueError):
                c.describe(1, 2, bad, 1)

    @patch.object(c.time, "sleep")
    @patch.object(c, "HTTPSConnection")
    def test_transport(self, conn, sleep):
        reply = Mock(status=200, length=len(RAW))
        reply.read.return_value = RAW
        get = conn.return_value.getresponse
        get.side_effect = [Mock(status=429), Mock(status=503), reply, Mock(status=403)]
        self.assertEqual(c.download("/test"), RAW)
        with self.assertRaises(ValueError):
            c.download("/test")
        get.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            c.download("/test")
        self.assertEqual(get.call_count, 9)
