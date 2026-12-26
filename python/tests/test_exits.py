import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from decimal import Decimal as D
from pathlib import Path

from dirac_research.convergence import main as converge
from dirac_research.exits import HOUR, evaluate, main, stats

if __package__:
    from .test_attribution import feed
    from .test_convergence import demo
else:
    from test_attribution import feed
    from test_convergence import demo


def sample(check=8, fill=8, path=(4, 0, 1), side="high", cap=4):
    spot = {i * HOUR: D(10000) for i in range(cap + 3)}
    perp = dict(spot)
    perp[2 * HOUR] += fill
    perp[4 * HOUR] = D(10003)
    closed = {i * HOUR: D(10000 + check) for i in range(1, cap + 2) if i != 2}
    closed.update({i * HOUR: D(10000 + x) for i, x in enumerate(path, 3)})
    return evaluate("A", dict(signal_ms=0, side=side), D(0), cap,
                    {"A": (spot, perp)}, {"A": (spot, closed)}, {"A": feed(None)})


class ExitTests(unittest.TestCase):
    def test_delayed_fills(self):
        t = sample()["trades"]
        self.assertEqual(t["lag1"]["entry_ms"], HOUR)
        self.assertEqual(t["lag2"], t["check"])
        h = t["half"]
        self.assertEqual((h["entry_order_ms"], h["entry_ms"]), (HOUR, 2 * HOUR))
        self.assertEqual((h["exit_order_ms"], h["exit_ms"]), (3 * HOUR, 4 * HOUR))
        self.assertEqual((h["reason"], h["gross_bps"]), ("goal", 5))
        self.assertEqual(t["full"]["hours"], 3)

    def test_touch_and_overshoot_cancel(self):
        for x, side in ((0, "high"), (-1, "high"), (1, "low")):
            self.assertEqual(set(sample(x, side=side)["trades"]), {"lag1", "lag2"})

    def test_fill_cross_cannot_cancel(self):
        r = sample(fill=-1, path=(-1,))["trades"]["full"]
        self.assertEqual((r["fill_bps"], r["hours"]), (-1, 2))

    def test_low_and_stop(self):
        r = sample(-8, -8, (-4, 1), "low")["trades"]
        self.assertEqual((r["half"]["hours"], r["full"]["hours"]), (2, 3))
        for side, x in (("high", 8), ("low", -8)):
            row = sample(x, x, (13 if x > 0 else -13,), side)["trades"]["full"]
            self.assertEqual((row["reason"], row["hours"]), ("stop", 2))

    def test_stop_only_control(self):
        r = sample(path=(0, 13, 1))["trades"]
        self.assertEqual((r["guard"]["reason"], r["guard"]["hours"]), ("stop", 3))
        self.assertEqual((r["full"]["reason"], r["full"]["hours"]), ("goal", 2))
        self.assertEqual(r["check"]["hours"], 4)

    def test_cap_and_funding(self):
        r = sample(path=(8, 8, 8))["trades"]
        self.assertEqual((r["full"]["reason"], r["full"]["hours"]), ("time", 4))
        self.assertEqual(r["full"]["pre_bps"], r["full"]["net_bps"])
        r = sample(cap=8)["trades"]
        self.assertIsNone(r["check"]["net_bps"])
        self.assertIsNotNone(r["half"]["net_bps"])

    def test_denominators(self):
        a, b = sample(), sample(check=0)
        r = stats([a, b], "full")
        self.assertEqual((r["n"], r["per_signal"]), (1, r["pre"] / 2))
        self.assertEqual(stats([a, a], "full")["nonoverlap"]["n"], 1)
        self.assertIsNone(stats([b], "full")["pre"])
        self.assertIsNone(stats([], "full")["per_signal"])

    def test_last_decision(self):
        row = sample(path=(6, 5, 0))["trades"]["full"]
        self.assertEqual((row["reason"], row["hours"]), ("goal", 4))
        self.assertEqual(sample(cap=1, path=())["trades"]["half"]["hours"], 1)

    def test_replay(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            demo(root)
            for s in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
                (root / (s + "-funding")).rename(root / s)
            four = root / "four"
            converge(["--batch03", tmp, "--z-threshold", "1.25", "--split", "2024-01-16",
                      "--output", str(four)])
            args = ["--batch03", tmp, "--batch04", str(four), "--funds", tmp, "--output"]
            for f in ("a", "b"):
                main(args + [str(root / f)])
            data = (root / "a").read_bytes()
            self.assertEqual(data, (root / "b").read_bytes())
            doc = json.loads(data)
            self.assertFalse(doc["execution_authorized"])
            self.assertEqual(len(doc["series"]), 6)
            for phases in doc["series"].values():
                for part in phases.values():
                    self.assertEqual(part["eligible"] + part["excluded"], part["signals"])
                    r = part["results"]
                    self.assertEqual(r["check"]["n"], r["full"]["n"])
                    self.assertEqual(r["lag2"]["n"], part["eligible"])
            with self.assertRaises(FileExistsError):
                main(args + [str(root / "a")])
            bad = json.loads(four.read_bytes())
            bad["series"]["BTCUSDT"]["train"]["total"] += 1
            four.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                main(args + [str(root / "bad")])
