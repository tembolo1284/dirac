import json
import unittest
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from dirac_research import coinbase_verify as v

H = v.H
ROW = b"3600000,7200000,1,5,2,3,0.01\n"
HEAD = b"start_ms,end_exclusive_ms,low,high,open,close,volume\n"


class VerifyTests(unittest.TestCase):
    def test_scope(self):
        grid, need, holds = v.schedule()
        self.assertEqual((grid.start, grid.stop), (1609110000, 1766628000))
        self.assertEqual(len(set(grid)-v.GAPS), 43747)
        self.assertFalse((need | holds) & v.GAPS)

    def test_exact(self):
        raw = b"[[3600,1,5,2.00,3,1e-2]]"
        _, t, values = next(v.decode(raw, H, 2*H))
        digest = sha256(b"3600000,1,5,2,3,1/100\n").hexdigest()
        self.assertEqual(v.compare(HEAD+ROW, {t: values}, {t}), (digest, digest))
        self.assertEqual(values[-1], Fraction(1, 100))

    def test_every_field(self):
        bars = {H: (1, 5, 2, 3, Fraction(1, 100))}
        for i in range(2, 7):
            parts = ROW.strip().split(b",")
            parts[i] += b"00000000000000001" if i == 6 else b".00000000000000001"
            with self.assertRaisesRegex(ValueError, "value mismatch"):
                v.compare(HEAD+b",".join(parts)+b"\n", bars, {H})

    def test_csv_shape(self):
        for data in [HEAD, HEAD+ROW*2, ROW, HEAD+ROW.replace(b"7200000", b"7200001"),
                     HEAD+ROW.replace(b"0.01", b"0.010")]:
            with self.assertRaises(ValueError):
                v.compare(data, {H: (1, 5, 2, 3, Fraction(1, 100))}, {H})

    def test_invalid_raw(self):
        good = b"[3600,1,5,2,3,4]"
        for row in [b"[3600]", good+b","+good, good.replace(b"3600", b"3601"),
                    good.replace(b",5,", b",1,"), good.replace(b"4]", b"0]"),
                    good.replace(b"4]", b"true]"), good.replace(b"4]", b"NaN]")]:
            with self.assertRaises(ValueError):
                list(v.decode(b"["+row+b"]", H, 2*H))

    def test_overlap(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            grid = range(H, 242*H, H)
            pages = []
            for a, b in [(H, 241*H), (241*H, 242*H)]:
                folder = root/str(a*1000)
                folder.mkdir()
                data = json.dumps([[t, 1, 5, 2, 3, 4] for t in (b, a)]).encode()
                p = dict(start_ms=a*1000, end_exclusive_ms=b*1000, rows=2,
                         bytes=len(data), sha256=sha256(data).hexdigest())
                pages.append(p)
                (folder/"body.json").write_bytes(data)
                (folder/"meta.json").write_text(json.dumps(p, indent=2, sort_keys=True)+"\n")
            bars, drops = v.rebuild(root, pages, grid)
            self.assertEqual(sorted(bars), [H, 241*H])
            self.assertIn(b"outside_history|at_end", drops)
            data = data.replace(b", 3,", b", 2,")
            (folder/"body.json").write_bytes(data)
            with self.assertRaisesRegex(ValueError, "digest"):
                v.rebuild(root, pages, grid)
            p["sha256"] = sha256(data).hexdigest()
            (folder/"meta.json").write_text(json.dumps(p, indent=2, sort_keys=True)+"\n")
            with self.assertRaisesRegex(ValueError, "boundary conflict"):
                v.rebuild(root, pages, grid)
