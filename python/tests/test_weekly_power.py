import unittest
from random import Random

from dirac_research import weekly_power as w


class WeeklyPowerTests(unittest.TestCase):
    def test_planning(self):
        self.assertAlmostEqual(w.planning(400, 50, 52, 1, .05)[0], 137.9248093)
        self.assertEqual(w.planning(400, 50, 52, 2, .05)[1], 792)
        self.assertEqual(w.planning(400, 50, 52, 2, .025)[1], 1005)
        for gap in (0, -1, True, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                w.planning(400, gap, 52, 2, .05)

    def test_decisions(self):
        win, loss, wide = (15, 10, 19, 12), (-5, -9, -2, -8), (1, -10, 9, -8)
        self.assertEqual(w.verdict([win, win]), "PROMISING")
        self.assertEqual(w.verdict([win, win], 20), "REJECTED")
        self.assertEqual(w.verdict([win, loss]), "REJECTED")
        for pair in (None, [wide, win], [win, (0, -5, 0, -4)], [win, (1, 0, 2, .1)]):
            self.assertEqual(w.verdict(pair), "INCONCLUSIVE")
        self.assertEqual(w.summary([None, [win, win]], 0, 0, 0), (1, 1, 0, 1))

    def test_bad_samples(self):
        for flags in ([True]*29+[False]*75, [1, 0]*52, [True, False]*51):
            self.assertIsNone(w.bounds(flags, list(range(len(flags)))))
        flags = [True, False]*52
        self.assertIsNone(w.bounds(flags, [0]*104))
        self.assertIsNone(w.bounds(flags, [1]*103+[None]))

    def test_direct_resampling(self):
        flags = [i % 3 == 0 for i in range(104)]
        values = [(i*i-2000)*1000000 for i in range(104)]

        def stats(ids):
            a = [values[i] for i in ids if flags[i]]
            b = [values[i] for i in ids if not flags[i]]
            mu = sum(a)/len(a)/1e6
            return mu, mu-sum(b)/len(b)/1e6

        rng = Random(90425)
        draws = [stats([(s+j) % 104 for s in rng.choices(range(104), k=26)
                        for j in range(4)]) for _ in range(9999)]
        pair = w.bounds(flags, values)
        for i, point in enumerate(stats(range(104))):
            d = sorted(row[i] for row in draws)
            self.assertEqual(pair[i], (point, 2*point-d[9749], 2*point-d[249], 2*point-d[9499]))
        self.assertEqual(w.trial((104, 7)), w.trial((104, 7)))
