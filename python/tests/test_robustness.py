import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path

from dirac_research import robustness as b


def event(f, offset, amount, exact=True):
    return dict(fold=f, day=b.FOLDS[f-1][0]+offset, price=D(2),
                net1=amount, exact_net1=amount if exact else None)


class RobustnessTests(unittest.TestCase):
    def test_shared_circular_plan(self):
        blocks, draws = b.plan(3, 39, [(0, 5), (10, 14)])
        self.assertEqual((blocks, draws), b.plan(3, 39, [(0, 5), (10, 14)]))
        self.assertIn((4, 0, 1), blocks)
        for draw in draws:
            days = [d for i in draw for d in blocks[i]]
            self.assertEqual(len(days), 9)
            self.assertTrue(set(days[:5]) <= set(range(5)))
            self.assertTrue(set(days[5:]) <= set(range(10, 14)))

    def test_ratio_and_centered_test(self):
        u = b.SCALE
        plan = ([(1,), (2,)], [[0, 0], [0, 1], [1, 1]]*13)
        result = b.bootstrap({1: (4*u, 2), 2: (-u, 1)}, 3*u, 3, plan)
        lo, hi, se, p = result
        self.assertEqual((lo, hi, p), (0, 3, 27/40))
        self.assertGreater(se, 0)

    def test_no_inference_empty_or_constant(self):
        for blocks in [[(1,)], [(2,)]]:
            self.assertIsNone(b.bootstrap({1: (2, 1)}, 2, 1, (blocks, [[0]]*39)))

    def test_holm_preserves_family_and_order(self):
        self.assertEqual(b.holm([.04, None, .01, .03]), [.09, None, .04, .09])
        self.assertEqual(b.holm([.7, .7]), [1, 1])

    def test_proxy_and_missing(self):
        rows = [event(1, 2, D(1)), event(1, 2, D(5), False), event(1, 2, None)]
        for track, n, mean in [("price", 3, 2), ("model", 2, 3), ("covered", 1, 1)]:
            s, _, sample = b.profile(rows, track)
            self.assertEqual((s["n"], s["mean_bps"], s["days"]), (n, mean, 1))
            self.assertIsNone(sample)

    def test_empty_subset(self):
        s, q, sample = b.profile([event(2, 5, D(1), False)], "covered")
        self.assertEqual((s["n"], s["mean_bps"], sample), (0, None, None))
        self.assertTrue(all(row[3] is None for row in q))

    def test_week_and_quarter_omission(self):
        s, q, _ = b.profile([event(1, 1, 3), event(2, 3, -1)], "model")
        self.assertEqual((s["omit_week_min"], s["omit_week_max"]), (-1, 3))
        self.assertEqual((q[0][-1], q[1][-1], s["positive"]), (-1, 3, 1))

    def test_concentration_and_missing_quarter(self):
        rows = [event(f, d, 3) for f in range(1, 8) for d in range(1, 36, 7)]
        self.assertIsNotNone(b.profile(rows, "model")[2])
        self.assertIsNone(b.profile(rows[5:], "model")[2])
        s, _, data = b.profile(rows + [rows[0]]*70, "model")
        self.assertLess(s["effective_weeks"], 3)
        self.assertIsNone(data)

    def test_changed_input_and_existing_output(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root/"report.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "changed input"):
                b.load(root, "0"*64)
            with self.assertRaisesRegex(ValueError, "output exists"):
                b.study(root, "", root)
