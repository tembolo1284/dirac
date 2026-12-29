import unittest
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory

from dirac_research import spot_metrics as m, spot_robustness as r
from dirac_research.history import sha256


class SpotRobustness(unittest.TestCase):
    def test_fractional_tail(self):
        d = m.distribution(list(map(D, [-20, 1]+[5]*19)))
        self.assertEqual((d["tail5"], d["p05"], d["median"]), (-19, 1, 5))

    def test_flat(self):
        d = m.distribution([D(0)])
        self.assertEqual((d["win_pct"], d["tail5"], d["skew"]), (0, 0, None))
        with self.assertRaises(ValueError):
            m.distribution([])

    def test_shared_clock(self):
        a = {p: int(p[1] == "H")*30 for p in m.orders(4)}
        b = {p: int(p[0] == "H")*30+2 for p in m.orders(4)}
        self.assertEqual(m.shifted(a, b), (2, 2))
        del a["LLLL"]
        with self.assertRaises(ValueError):
            m.shifted(a, b)

    def test_disjoint_hours(self):
        self.assertEqual(m.shifted({"H": 3, "L": 8}, {"H": 10, "L": 2}), (-6, 7))

    def test_matching(self):
        x = dict(key="A", lag=1, z="2", net={"H": 1, "L": 1})
        y = dict(x, lag=2, z="3", net={"H": 4, "L": 4})
        a, b = m.delay([x, y, dict(y, key="B")])
        self.assertEqual((a["n"], a["only2"], a["d_lo"]), (1, 1, 3))
        self.assertEqual((b["n"], b["excluded_z"], b["d_lo"]), (0, 1, None))
        with self.assertRaises(ValueError):
            list(m.delay([x, x]))

    def test_stop_attribution(self):
        rows = [dict(hit=i < 3, d4_lo=D(v)) for i, v in enumerate([8, -4, 0, 0])]
        a = m.stops(rows)
        self.assertEqual([a[k] for k in ("hits", "helped", "hurt", "tied")], [3, 1, 1, 1])
        self.assertEqual((a["saved_per_entry"], a["forgone_per_entry"], a["delta4"]), (2, 1, 1))

    def test_prefix(self):
        paths = {p: [[1, p[0]]] for p in m.orders(2)}
        self.assertEqual(m.ambiguous_hours(paths), set())
        paths["HL"] = [[1, "new"]]
        self.assertEqual(m.ambiguous_hours(paths), {1})

    def test_accounting(self):
        row = dict(rule="1h", lag="1", signal_ms="0", entry_ms=str(r.HOUR),
                   side="high", series="BTCUSDT", fold="1", z="2", bars=0, ambiguous=0,
                   low1=-2, high1=-2, low2=-4, high2=-4, low5=-10, high5=-10,
                   max_mae=0, max_draw=0, d4_lo=0, gap_possible=0)
        xs = [dict(path=p, fills='[[1,"time",100,100000000,0]]', gross=0,
                   net1=-2, net2=-4, net5=-10, mfe=0) for p in ("H", "L")]
        self.assertEqual(r.entry(row, xs, {})["low2"], -4)
        for bad in ([xs[0]], [xs[0], xs[0]], [xs[0], dict(xs[1], net2=4)]):
            with self.assertRaises(ValueError):
                r.entry(row, bad, {})

    def test_source(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root/"SHA256SUMS"
            p.write_text("x")
            pin = sha256(p)
            p.write_text("y")
            with self.assertRaisesRegex(ValueError, "wrong publication"):
                r.study(root, pin, root/"out")
            self.assertFalse((root/"out").exists())
