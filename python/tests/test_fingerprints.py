import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from dirac_research import research_registry as reg

SPEC = Path(__file__).resolve().parents[2] / "fixtures/experiment-v1.json"


class FingerprintTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "test.db"
        self.inputs = json.loads(SPEC.read_text())
        self.cli("init")
        for name in ("basis", "renamed"):
            self.cli("strategy", name, "Fixture only")

    def cli(self, *args):
        return reg.run(["--db", str(self.db), *map(str, args)])

    def study(self, key=None, strategy="basis", rev="a", raw=None, parent=None):
        args = ["--strategy", strategy, "--revision", rev * 40]
        args += ["--spec", SPEC] if raw is None else ["--params", raw]
        if key is None:
            return self.cli("preflight", *args)
        if parent:
            args += ["--parent", parent]
        return self.cli("record", key, "REJECTED", "COSTS", "Fixture only",
                        "--evidence", SPEC, *args)

    def test_read_only(self):
        before = self.db.read_bytes()
        self.assertEqual(self.study()["status"], "NEW")
        self.assertEqual(before, self.db.read_bytes())

    def test_normalization(self):
        p = dict(reversed(list(self.inputs.items())))
        p["entry"] = {"z": 2.0, "lag_hours": 1.0}
        self.assertEqual(self.study(), self.study(raw=json.dumps(p)))

    def test_rename_and_review(self):
        first = self.study("A")
        self.cli("decide", "A", "DORMANT", "FEES", "Recheck", "--review", "2027-01-01")
        hit = self.study(strategy="renamed")
        self.assertEqual(hit["fingerprint"], first["fingerprint"])
        self.assertEqual(hit["exact"][0]["review"], "2027-01-01")
        self.assertEqual(hit["exact"][0]["state"], "DORMANT")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "Duplicate experiment A"):
            self.study("B", strategy="renamed")
        self.assertEqual(self.cli("verify"), {"verified": 1, "decisions": 2})

    def test_revision(self):
        first = self.study("A")
        new = self.study("B", rev="b")
        self.assertEqual(new["status"], "CHANGED_REVISION")
        self.assertEqual(first["design"], new["design"])
        self.assertNotEqual(first["fingerprint"], new["fingerprint"])
        self.assertEqual(new["other_revisions"][0]["id"], "A")

    def test_sensitive_fields(self):
        self.study("A")
        for key, value in dict(method="other", legs=self.inputs["legs"][::-1],
                               dataset_sha256="f"*64, split=None, lookback_hours=48,
                               entry={"z": 3}, exit={"hold_hours": 4},
                               costs_bps={"fee_per_fill": 0.1}).items():
            with self.subTest(field=key):
                self.assertEqual(self.study(raw=json.dumps({**self.inputs, key: value}))["status"], "NEW")

    def test_repeat(self):
        self.study("A")
        self.study("B", rev="b")
        with self.assertRaises(sqlite3.IntegrityError):
            self.study("C", parent="B")
        self.assertEqual(self.study("C", parent="A")["status"], "REPEAT")
        self.assertEqual(len(self.study()["exact"]), 2)
        self.assertEqual(self.cli("show", "A")["children"], ["C"])

    def test_legacy(self):
        self.study("A", raw='{"z":2}')
        self.assertEqual(self.study(raw='{"z":2.0}')["status"], "DUPLICATE")
        self.assertEqual(self.study(strategy="renamed", raw='{"z":2}')["status"], "NEW")

    def test_input_validation(self):
        for key, value in dict(dataset_sha256="bad", split="2024-02-01", legs=[],
                               costs_bps={"fee": True}, lookback_hours=False, label="B").items():
            with self.subTest(field=key), self.assertRaises(ValueError):
                self.study("A", raw=json.dumps({**self.inputs, key: value}))
        for raw in ('{"x":1.00000000000000001}', '{"x":1e-500}', '{"x":1,"x":2}'):
            with self.assertRaises(ValueError):
                self.study("A", raw=raw)
        self.assertEqual(self.cli("list"), [])

    def test_restore(self):
        expected = self.study("A")["fingerprint"]
        target = self.db.with_name("backup.db")
        self.cli("backup", target)
        self.db = target
        self.assertEqual(self.cli("show", "A")["fingerprint"], expected)
        self.assertEqual(self.study()["status"], "DUPLICATE")

    def test_racing_records(self):
        gate = Barrier(2)

        def attempt(key):
            gate.wait(timeout=10)
            try:
                return self.study(key)["status"]
            except sqlite3.IntegrityError as exc:
                self.assertIn("Duplicate experiment", str(exc))
                return "BLOCKED"

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(attempt, ["A", "B"])), ["BLOCKED", "NEW"])
        self.assertEqual(self.cli("verify"), {"verified": 1, "decisions": 1})
