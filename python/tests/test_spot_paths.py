import csv
import json
import unittest
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from dirac_research import spot_paths as p, spot_study as st
from dirac_research.history import Candle, month_bounds

T = month_bounds("2024-05")[0]
H = p.HOUR
ROW = dict(series="BTCUSDT", lag="1", fold="1", z="2", hold="4", side="high",
           signal_ms=str(T-H), entry_ms=str(T), exit_ms=str(T+4*H), early="True", matched="False")


def bars(*items):
    return [tuple(p.BASE+v*p.UNIT for v in row) for row in items+((0,)*4,)*(5-len(items))]


def replay(name, *data, path="HHHH"):
    return p.simulate(T, bars(*data), p.RULES[name], path)


class SpotPaths(unittest.TestCase):
    def test_control_costs(self):
        r = replay("4h")
        self.assertEqual([r[k] for k in ("gross", "net1", "net2", "net5")], [0, -2, -4, -10])
        r = replay("1h", (0, 10, -30, 0), (100, 900, -800, 0), path="H")
        self.assertEqual((r["net2"], r["mfe"], r["mae"]), (D("95.98"), 100, 30))

    def test_gap(self):
        for move, why in ((-200, "stop"), (200, "target")):
            r = replay("fixed", (0,)*4, (move,)*4)
            self.assertEqual((r["fills"][0][1], r["gross"], r["gap"]), (why, move, 1))

    def test_ambiguous(self):
        rows = p.scenarios(T, bars((0, 120, -70, 0)), p.RULES["trail"])
        self.assertEqual(len({r["path"] for r in rows}), 16)
        self.assertEqual(p.bounds(rows)["bars"], 1)
        self.assertEqual([rows[0][k] for k in ("gross", "mfe", "mae", "draw")], [90, 120, 0, 20])
        self.assertEqual((rows[-1]["gross"], rows[-1]["mfe"]), (-50, 0))

    def test_thin(self):
        r = replay("thin", (0, 120, -70, 0))
        self.assertEqual([x[2] for x in r["fills"]], [25, 75])
        self.assertEqual(r["gross"], D("-12.5"))

    def test_trail_already_crossed(self):
        r = replay("thin", (0, 200, 0, 90), (90, 110, 90, 110))
        self.assertEqual([x[1:3] for x in r["fills"]], [("target", 25), ("target", 25), ("trail", 50)])
        self.assertEqual(r["gross"], 100)

    def test_thesis(self):
        r = replay("floor", (0, 0, -60, 0))
        self.assertEqual((r["fills"][0][1], r["gross"]), ("thesis", -30))

    def test_cohort(self):
        rows = [ROW, dict(ROW, series="ETHUSDT", side="low"), dict(ROW, series="BTCUSDT-ETHUSDT")]
        self.assertEqual(st.cohort(rows), ([ROW], dict(long_spot=1, short_spot=1, pairs=1)))
        with self.assertRaises(ValueError):
            st.cohort([ROW, ROW])
        with self.assertRaises(ValueError):
            st.cohort([dict(ROW, entry_ms=str(T+H))])

    def test_designs(self):
        self.assertEqual(len({d["design"] for d in st.designs().values()}), 96)
        with self.assertRaises(ValueError):
            p.policy((4, 50, 100, 0, 40, 0, 100))

    def test_replay_files(self):
        book = {t: Candle("spot", ROW["series"], t, t+H, *([D(1)]*5), 1)
                for t in range(T, T+5*H, H)}
        with TemporaryDirectory() as tmp, patch.object(st, "inputs", return_value=([ROW], {ROW["series"]: book})):
            a, b = Path(tmp)/"a", Path(tmp)/"b"
            for folder in (a, b):
                st.study(None, None, folder)
            for f in a.iterdir():
                self.assertEqual(f.read_bytes(), (b/f.name).read_bytes())
            with (a/"paths.csv").open() as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 114)
            self.assertTrue(all(sum(fill[2] for fill in json.loads(r["fills"])) == 100 for r in rows))
            with self.assertRaises(ValueError):
                st.study(None, None, a)
