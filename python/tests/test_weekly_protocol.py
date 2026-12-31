import unittest
from hashlib import sha256

from dirac_research import weekly_protocol as p


class ProtocolTests(unittest.TestCase):
    def test_contract(self):
        self.assertEqual(sha256(p.encoded()).hexdigest(),
                         "a9aaccc639e2fa76ef8480cbf1656be529cfa3fca3dd4c03407cadc5424b635a")
        self.assertEqual((p.ROOT/"coinbase-weekly-v2.json").read_bytes(), p.encoded())
        self.assertEqual(p.net(100, 100), -110000000)
        self.assertEqual(p.net(100, 101), -10549750)

    def test_clocks(self):
        times = p.calendar("history")
        self.assertEqual((len(times), len(p.hours(times))), (260, 781))
        t = p.FIRST+300*p.WEEK
        cut = t-169*p.H
        self.assertEqual(p.calendar("prospective", cut-1)[0], t)
        future = p.calendar("prospective", cut)
        self.assertEqual((future[0], len(future), len(p.hours(future))), (t+p.WEEK, 104, 313))
        for phase, stamp in (("history", cut), ("prospective", None), ("prospective", p.FIRST)):
            with self.assertRaises(ValueError):
                p.calendar(phase, stamp)

    def test_coverage(self):
        times = p.calendar("history")
        rows = [(h, 100, 100) for h in p.hours(times)]
        for bad in (rows[:313], rows[1:], rows[::-1], rows+[rows[-1]],
                    [rows[1]]+rows[1:], [(rows[0][0], True, 2)]+rows[1:]):
            out = p.review(bad, "history")
            self.assertEqual((out["reason"], out["primary"]), ("coverage", "INCONCLUSIVE"))
        self.assertEqual(p.review(rows, "history")["active"], 0)

    def test_primary_and_stress(self):
        times = p.calendar("history")
        bars = {h: [h, 1000000, 1000000] for h in p.hours(times)}
        for i, t in enumerate(times):
            bars[t-p.H][2] -= int(i % 2 == 0)
            bars[t+73*p.H][1] += (12000 if i % 2 == 0 else 0) + i % 7
        out = p.review(bars.values(), "history")
        self.assertEqual((out["active"], out["control"]), (130, 130))
        self.assertEqual((out["primary"], out["sensitivity20"]), ("PROMISING", "REJECTED"))
        self.assertFalse(out["execution_authorized"])
