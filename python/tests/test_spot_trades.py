import unittest
from dataclasses import replace
from decimal import Decimal as D

from dirac_research import spot_paths as p, spot_trades as tr
from dirac_research.trade_study import stress


def replay(rule, moves, discrete=False):
    xs = tuple(p.BASE+i*p.UNIT for i in moves)
    bar = xs[0], max(xs), min(xs), xs[-1]
    bars = [bar]+[(xs[-1],)*4]*239+[(xs[-1],)]
    out, amb = p.simulate(1, bars, p.RULES[rule], None, steps=60, tape={0: xs}, discrete=discrete)
    assert not amb
    (fills, result), = out.items()
    return fills, result["gross"]


def line(i, t):
    return f"{i},100,2,200,{t},False,True\n".encode()


class TradeTests(unittest.TestCase):
    def test_units_and_equal_times(self):
        for day, scale in ((0, 1), (1735689600000, 1000)):
            end = (day+60000)*scale
            rows = tr.scan([line(1, end-1), line(2, end-1), line(3, end)], day, [day])
            c = tr.Candle("spot", "BTCUSDT", day, day+60000, *(D(100),)*4, D(4), 2)
            self.assertEqual(tr.reconcile(c, rows[day]), (100, 100))
            with self.assertRaises(ValueError):
                tr.reconcile(replace(c, high=D(101)), rows[day])

    def test_bad_order_ids_and_units(self):
        for x in (line(1, 1), line(3, 1), line(2, 0), line(2, tr.DAY)):
            with self.assertRaises(ValueError):
                tr.scan([line(1, 1), x], 0, [0])
        with self.assertRaises(ValueError):
            tr.scan([line(2, 1), line(2, 60000)], 0, [0, 60000])

    def test_first_crossing(self):
        self.assertEqual(replay("fixed", [0, 130, -80, 0], True)[1], 100)
        self.assertEqual(replay("fixed", [0, -80, 130, 0])[1], -50)
        self.assertEqual(replay("fixed", [0, -80, 130, 0], True)[1], -80)

    def test_before_final_high(self):
        moves = [0, 110, 60, 200, 0]
        self.assertEqual(replay("trail", moves)[1], 85)
        self.assertEqual(replay("trail", moves, True)[1], 80)

    def test_cap_and_time(self):
        fills, _ = replay("thin", [0, 110, 120, 110], True)
        self.assertEqual([(i, q) for i, _, q, _, _ in fills], [(0, 25), (60, 25), (240, 50)])
        self.assertEqual(replay("1h", [0, 130, -80, 0], True)[1], 0)

    def test_bad_tape(self):
        with self.assertRaises(ValueError):
            p.simulate(1, [(p.BASE,)*4]*61, p.RULES["1h"], None, steps=60, tape={0: (1,)})

    def test_unsampled_minute_still_branches(self):
        bars = [(p.BASE,)*4]*241
        bars[1] = tuple(p.BASE+i*p.UNIT for i in (0, 110, -60, 0))
        out, amb = p.simulate(1, bars, p.RULES["fixed"], None, steps=60, tape={0: (p.BASE,)})
        self.assertEqual((len(out), amb), (2, {1}))

    def test_exit_cost(self):
        fills = [(0, "target", 50, p.BASE, 0), (1, "time", 50, p.BASE, 0)]
        self.assertEqual(stress(fills, -4, 5), D("-6.4995"))
