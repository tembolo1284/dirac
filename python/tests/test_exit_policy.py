import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from dirac_research import fingerprints as fp, research_registry as registry
from dirac_research.exit_policy import SpotPlan, experiment
from dirac_research.exit_replay import Event, Replay
from dirac_research.quote_contract import strict_json

FIX = Path(__file__).resolve().parents[2] / "fixtures"
CONFIG = strict_json(FIX / "exit10a.json")
PLAN = SpotPlan.parse(CONFIG["entry"], CONFIG["exit"])


def event(i, kind, *args):
    return Event(i, PLAN.created_ms + i, kind, args)


def bid(i, price):
    return event(i, "bid", i, PLAN.created_ms + i, price, 1)


def spec(plan=PLAN):
    return experiment(plan, "0" * 64)


class ExitPolicyTests(unittest.TestCase):
    def test_strict_contract(self):
        raw = PLAN.exit.spec()
        for k in raw:
            with self.subTest(missing=k), self.assertRaises(ValueError):
                SpotPlan.parse(PLAN.entry(), {f: v for f, v in raw.items() if f != k})
        for name, value in dict(schema="v2", extra=1, target_ticks=False, take_lots=0,
                                stop_ticks=1000, owner="two", max_gap_ms=0, max_age_ms=-1,
                                trail_ticks=2.5, hold_ms=10**16, thesis_bid_ticks=950,
                                priority=["target"], siblings="unlinked", fallback="ignore").items():
            with self.subTest(key=name), self.assertRaises(ValueError):
                fp.identity("spot", "b"*64, fp.encode({**spec(), "exit": {**raw, name: value}}))
        for entry in ({"side": "short"}, {"limit_ticks": True}, {"lots": 0}, {"created_ms": 0}):
            with self.assertRaises(ValueError):
                SpotPlan.parse({**PLAN.entry(), **entry}, raw)

    def test_each_input_changes_design(self):
        def identity(p, revision="a"*64):
            return fp.identity("spot", revision, fp.encode(p))

        original = identity(spec())
        for field, value in PLAN.exit.spec().items():
            if type(value) is int:
                updated = replace(PLAN, exit=replace(PLAN.exit, **{field: value + 1}))
                new = identity(spec(updated))
                self.assertNotEqual(original["design"], new["design"], field)
                self.assertNotEqual(original["fingerprint"], new["fingerprint"], field)
        self.assertNotEqual(original["design"], identity(spec(replace(PLAN, lots=101)))["design"])
        self.assertEqual(original, identity(dict(reversed(list(spec().items())))))
        later = identity(spec(), "b"*64)
        self.assertEqual(original["design"], later["design"])
        self.assertNotEqual(original["fingerprint"], later["fingerprint"])

    def test_legacy_hash_unchanged(self):
        old = fp.identity("legacy", "a"*40, (FIX / "experiment-v1.json").read_text())
        self.assertEqual(old["fingerprint"],
                         "3a0e88bbcdec49993f06c898d3687344839bfe6cdcb9827159793f3bd5f80095")

    def test_registry_variants_are_new_and_linkable(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.db"

            def call(*args):
                return registry.run(["--db", str(path), *args])

            def inputs(plan):
                return ["--strategy", "spot", "--revision", "a"*64, "--params", fp.encode(spec(plan))]

            evidence = ["--evidence", str(FIX / "exit10a.txt")]
            call("init")
            call("strategy", "spot", "Synthetic test")
            call("record", "A", "RESEARCHING", "TEST", "Initial", *evidence, *inputs(PLAN))
            before = path.read_bytes()
            self.assertEqual(call("preflight", *inputs(PLAN))["status"], "DUPLICATE")
            other = replace(PLAN, exit=replace(PLAN.exit, trail_ticks=41))
            hit = call("preflight", *inputs(other))
            self.assertEqual(hit["status"], "NEW")
            self.assertEqual([x["id"] for x in hit["other_exits"]], ["A"])
            self.assertEqual(call("preflight", *inputs(replace(PLAN, lots=200)))["other_exits"], [])
            self.assertEqual(before, path.read_bytes())
            call("record", "B", "RESEARCHING", "TEST", "New trail", "--parent", "A",
                 *evidence, *inputs(other))
            self.assertEqual(call("show", "A")["children"], ["B"])
            self.assertEqual(call("verify")["decisions"], 2)

    def test_order_budget_and_recovery(self):
        r = Replay(PLAN)
        for e in [event(1, "buy", 40), event(2, "cancel_entry"), event(3, "entry_done", 60),
                  event(4, "linked", 1, 40)]:
            r.apply(e)
        r = r.restart()
        self.assertEqual((r.state.position, r.state.reserved, r.state.covered), (40, 40, 0))
        r.apply(event(5, "ack", 1, 40))
        r.apply(bid(6, 1105))
        fill = event(7, "take", 1, 10)
        r.apply(fill)
        r = r.restart()
        self.assertEqual(r.apply(fill), "duplicate")
        self.assertEqual((r.state.position, r.state.reserved, r.state.covered), (30, 30, 0))
        self.assertTrue(r.state.freeze_and_reconcile)
        for e in [event(7, "take", 1, 5), event(8, "stop", 2, 30),
                  event(9, "ack", 1, 30), event(10, "reconfirm", 1, 31)]:
            with self.assertRaises(ValueError):
                r.apply(e)
        r.apply(event(11, "reconfirm", 1, 30))
        self.assertEqual((r.state.covered, r.state.gap_ms, r.state.freeze_and_reconcile), (30, 8, 0))
        r.apply(bid(12, 1180))
        r = r.restart()
        r.apply(bid(13, 1140))
        self.assertEqual((r.state.signal, r.state.desired_sale), ("trail", 30))
        r.apply(event(14, "stopped", 1, 30))
        self.assertFalse(r.state.row()[-1])
        r.apply(event(15, "clear", 1))
        self.assertTrue(r.state.row()[-1])

    def test_boundary_gap_and_late_execution(self):
        r = Replay(PLAN)
        for e in [event(1, "buy", 40), event(2, "stop", 1, 40), event(11, "ack", 1, 40),
                  event(12, "cancel_entry"), event(13, "buy", 2)]:
            r.apply(e)
        self.assertEqual((r.state.breached, r.state.freeze_and_reconcile, r.state.gap_ms), (1, 1, 10))
        self.assertEqual((r.state.position, r.state.covered), (42, 40))
        r.apply(event(14, "cancel", 1))
        r.apply(event(15, "stopped", 1, 40))
        self.assertEqual((r.state.position, r.state.reserved, r.state.covered), (2, 0, 0))
        with self.assertRaises(ValueError):
            r.apply(event(16, "stop", 2, 2))

    def test_freshness_and_trigger_priority(self):
        r = Replay(replace(PLAN, exit=replace(PLAN.exit, hold_ms=10)))
        r.apply(event(1, "buy", 100))
        stale = event(10, "bid", 1, PLAN.created_ms + 4, 1500, 1)
        self.assertEqual(r.apply(stale), "stale")
        self.assertEqual((r.state.high, r.state.decision), (0, 0))
        r.apply(bid(11, 950))
        self.assertEqual(r.state.signal, "stop")
        r.apply(bid(12, 1150))
        self.assertEqual((r.state.decision, r.state.desired_sale), (11, 100))

    def test_zero_fills_and_inactive_legs(self):
        r = Replay(PLAN)
        r.apply(bid(1, 1300))
        r.apply(event(2, "cancel_entry"))
        r.apply(event(3, "entry_done", 100))
        self.assertEqual((r.state.high, r.state.deadline, r.state.gap_ms), (0, 0, 0))
        self.assertTrue(r.state.row()[-1])
        with self.assertRaises(ValueError):
            r.apply(event(4, "buy", 1))
