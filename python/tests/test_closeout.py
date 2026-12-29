import tempfile
import unittest
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from dirac_research import closeout as f


def point(net, proxy=False):
    x = dict.fromkeys(f.c.FIELDS, D(0))
    x.update(status="proxy" if proxy else "no_payment", turnover=D(4),
             gross=D(net)+4, need1=-D(net), net1=D(net), net0=D(net)+4,
             exact_net1=None if proxy else D(net), exact_fund=None if proxy else D(0))
    return x


class CloseoutTests(unittest.TestCase):
    def test_paired_difference(self):
        pairs = [{1: point(a), "selected": point(b)}
                 for a, b in ((-2, -3), (-3, -3), (-4, -2), (-3, -6))]
        stats, x = f.compare(pairs, 1)
        self.assertEqual(stats["net1"], -3)
        self.assertEqual(x["delta1"], D("0.5"))
        self.assertEqual((x["better"], x["tied"], x["worse"]), (2, 1, 1))

    def test_empty_is_missing(self):
        stats, x = f.compare([], 1)
        self.assertIsNone(stats["exact_all"])
        self.assertIsNone(x["delta1"])
        self.assertIsNone(x["price1"])

    def test_proxy_does_not_count_as_exact(self):
        p = point(-2, True)
        stats, x = f.compare([{1: p, "selected": p}], 1)
        self.assertEqual(stats["proxy"], 1)
        self.assertIsNone(stats["exact_all"])
        self.assertEqual(x["delta1"], 0)

    def test_grid(self):
        grid = {h: point(0) for h in f.w.HOLDS}
        self.assertTrue(f.matched(grid))
        grid[24] = {"status": "boundary"}
        self.assertFalse(f.matched(grid))
        del grid[24]
        with self.assertRaises(ValueError):
            f.matched(grid)

    def test_original_values(self):
        f.verify_summary({"x": D("0.10"), "y": None}, {"x": "0.1", "y": ""})
        with self.assertRaises(ValueError):
            f.verify_summary({"x": None}, {"x": "0"})

    def test_event_identity(self):
        row = dict.fromkeys(f.w.EVENTS.split(), "1")
        with self.assertRaisesRegex(ValueError, "identity"):
            f.sweep([row], {}, {}, [dict(row, signal_ms="2")])

    def test_keep_same_events(self):
        row = dict.fromkeys(f.w.EVENTS.split(), "1")
        old = dict(row, **{k: str(v) for k, v in point(-3).items()})
        def evaluate(r, h, *args):
            if r["signal_ms"] == "2" and h == 8:
                return {"status": "gap"}, []
            return point(-3), []
        with patch.object(f.c, "evaluate", evaluate):
            groups, _, ledger = f.sweep([row, dict(row, signal_ms="2")], {}, {},
                                         [old, dict(old, signal_ms="2")])
        self.assertEqual(len(ledger), 2)
        self.assertEqual([x[10] for x in ledger], [True, False])
        self.assertEqual(len(groups["ALL", 1, 0]), 1)
        self.assertEqual(len(groups["1", 1, 1]), 1)

    def test_frozen_first_decisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp)/"r.db"
            f.reg.publish(db)
            rows = [f.j.record("ADAUSDT", 1, m, "a"*40, "b"*64, dict(
                metrics=dict(model=dict(holm7="0.01", support7="ok", mean_bps="-3")),
                carry=dict(proxy="2", n="2", usable="2", no_payment="0", marked="0", exact_all="")
            )) for m in ("model", "exact")]
            pin = sha256(f.j.manifest(rows)).hexdigest()
            f.j.register(db, rows, pin)
            f.reg.run(["--db", str(db), "decide", rows[0]["id"], "DORMANT", "WAIT", "Wait"])
            before = db.read_bytes()
            with patch.object(f.b, "SERIES", ["ADAUSDT"]), patch.object(f.w, "LAGS", (1,)):
                self.assertEqual(f.evidence(db, pin), rows[0]["evidence"])
                with self.assertRaisesRegex(ValueError, "plan mismatch"):
                    f.evidence(db, "0"*64)
            self.assertEqual(before, db.read_bytes())
