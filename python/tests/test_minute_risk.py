import unittest
from decimal import Decimal as D

from dirac_research import exit_risk as r, spot_paths as p


def bar(*x):
    return tuple(p.BASE+v*p.UNIT for v in x)


class MinuteRisk(unittest.TestCase):
    def test_fractional_tail(self):
        d = r.risk([D(-100), D(-40)]+[D(0)]*28)
        self.assertEqual((d["var95"], d["es95"], d["es99"]), (40, 80, 100))
        with self.assertRaises(ValueError):
            r.risk([])

    def test_same_clock(self):
        a, b = [[dict(choices={0:k}, net2=D(v)) for k, v in zip("HL", xs)]
                for xs in ((100,-50),(90,-60))]
        d = r.paired(a, b, "net2")
        self.assertEqual((d["delta_lo"], d["delta_hi"]), (10, 10))
        with self.assertRaises(ValueError):
            r.paired(a[:1], b[1:], "net2")

    def test_cross_zero(self):
        self.assertEqual(r.difference(4, -5), dict(delta=9, saved=5, added=0, extra=4, forgone=0))
        self.assertEqual(r.difference(-3, 8), dict(delta=-11, saved=0, added=3, extra=0, forgone=8))

    def test_partial_peak(self):
        bars = [bar(0,200,0,160)]+[bar(160,160,160,160)]*3+[bar(160)]
        leaves, _ = r.paths(1, bars, p.RULES["trail"], 1)
        self.assertEqual({(v["mfe"],v["peak"],v["gross"],v["giveback"]) for v in leaves},
                         {(200,150,130,20)})

    def test_same_fills_different_excursions(self):
        bars = [bar(0,20,-60,0)]*4+[bar(0)]
        leaves, amb = r.paths(1, bars, p.RULES["stop"], 1)
        self.assertFalse(amb)
        self.assertEqual({x["mfe"] for x in leaves}, {0,20})
        self.assertEqual(r.quality([leaves])["capture_n"], 0)

    def test_minute_gap(self):
        bars = [bar(0,0,0,0)]+[bar(-80,-80,-80,-80)]*239+[bar(-80)]
        leaves, _ = r.paths(1, bars, p.RULES["floor"])
        self.assertEqual([(x["gross"],x["adverse_gap"],x["choices"]) for x in leaves],
                         [(-80,1,{})])

    def test_exhaustive_pairing(self):
        bars = [bar(0,110,-40,105), bar(105,150,100,140),
                bar(140,160,90,100), bar(100,100,0,0), bar(0)]
        base = p.scenarios(1, bars, p.RULES["floor"])
        floor, _ = r.paths(1, bars, p.RULES["floor"], 1)
        for terms in p.RULES.values():
            leaves, _ = r.paths(1, bars, terms, 1)
            ds = []
            for a in base:
                order = a["path"][:terms[0]]
                b = p.simulate(1, bars, terms, order)
                hit, = [x for x in leaves if r.compatible(x["choices"], dict(enumerate(order)))]
                for k in ("fills","net2","mfe","mae"):
                    self.assertEqual(hit[k], b[k])
                ds.append(a["net2"]-b["net2"])
            d = r.paired(floor, leaves, "net2")
            self.assertEqual((d["delta_lo"],d["delta_hi"]), (min(ds),max(ds)))
