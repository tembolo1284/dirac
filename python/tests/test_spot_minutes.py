import unittest
from dataclasses import replace
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory

from dirac_research import spot_paths as p
from dirac_research.history import Candle
from dirac_research.spot_minutes import MINUTE, obtain, reconcile


def bar(*bps):
    return tuple(p.BASE+x*p.UNIT for x in bps)


def replay(rule, prefix):
    last = prefix[-1][-1]
    bars = prefix+[(last,)*4]*(240-len(prefix))+[(last,)]
    return p.simulate(1, bars, p.RULES[rule], None, steps=60)


class MinuteTests(unittest.TestCase):
    def test_hourly_exhaustive(self):
        for high in (40, 100, 170):
            for low in (-60, -30, 0):
                bars = [bar(0, high, low, 0)]*4+[bar(0)]
                for args in p.RULES.values():
                    paths = p.scenarios(1, bars, args)
                    got, amb = p.simulate(1, bars, args, None)
                    self.assertEqual(set(got), {x["fills"] for x in paths})
                    self.assertEqual(len(amb), p.bounds(paths)["bars"])

    def test_same_minute(self):
        got, amb = replay("fixed", [bar(0, 110, -60, 0)])
        self.assertEqual(amb, {0})
        self.assertEqual({v["gross"] for v in got.values()}, {-50, 100})

    def test_earlier_stop(self):
        got, amb = replay("fixed", [bar(0, 0, -60, 0), bar(0, 110, 0, 0)])
        self.assertFalse(amb)
        self.assertEqual(next(iter(got.values()))["gross"], -50)

    def test_gap(self):
        got, _ = replay("stop", [bar(0, 0, 0, 0), bar(-90, -90, -90, -90)])
        self.assertEqual(next(iter(got))[0], (1, "stop", 100, bar(-90)[0], 1))

    def test_intermediate_trail(self):
        got, _ = replay("trail", [bar(0, 110, 0, 60), bar(60, 200, 0, 0)])
        self.assertEqual(next(iter(got.values()))["gross"], 85)
        hourly = [bar(0, 200, 0, 0)]*4+[bar(0)]
        gross = {x["gross"] for x in p.scenarios(1, hourly, p.RULES["trail"])}
        self.assertEqual(gross, {130})

    def test_hourly_capacity_and_deadline(self):
        got, _ = replay("thin", [bar(0, 110, 0, 110)])
        self.assertEqual([x[:3] for x in next(iter(got))],
                         [(0, "target", 25), (60, "target", 25), (240, "time", 50)])

    def test_reconciliation(self):
        h = Candle("spot", "BTCUSDT", 0, p.HOUR, *(D(1),)*5, 1)
        c = [replace(h, open_time_ms=i*MINUTE, available_at_ms=(i+1)*MINUTE) for i in range(60)]
        reconcile(h, c)
        for bad in (c[:-1], c[::-1], [replace(c[0], high=D(2))]+c[1:]):
            with self.assertRaises(ValueError):
                reconcile(h, bad)

    def test_offline_cache(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                obtain(Path(tmp), "a.zip", "unused", False)
            d = Path(tmp)/"a"
            d.mkdir()
            (d/"a.zip").write_bytes(b"bad")
            (d/"a.zip.CHECKSUM").write_text("0"*64+"  a.zip")
            with self.assertRaises(ValueError):
                obtain(Path(tmp), "a.zip", "unused", False)
