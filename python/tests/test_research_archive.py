import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dirac_research import research_archive as arc
from dirac_research import research_registry as reg


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.db = self.home / "preview.sqlite3"
        self.cli("init")
        self.enterContext(patch.object(arc, "release", return_value="b"*40))
        self.doc = dict(schema="dirac-panel-v1", start="2021-01", end="2025-12",
                        complete=False, execution_authorized=False,
                        assets={"BTCUSDT": {"totals": {"paired": 43805}, "inputs_sha256": {}}})
        self.a = self.save("batch08a/run.a/coverage.json", self.doc)

    def cli(self, *args):
        return reg.run(["--db", str(self.db), *map(str, args)])

    def save(self, path, doc):
        p = self.home / "dirac-data" / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc))
        return p

    def apply(self, rows):
        return arc.apply(self.db, self.home, rows, arc.digest(arc.manifest(rows)))

    def test_duplicate_and_replay(self):
        self.save("batch08a/run.b/coverage.json", self.doc)
        rows = arc.inventory(self.home)
        self.assertEqual(len(rows[0]["sources"]), 2)
        self.assertEqual(self.apply(rows), 1)
        key = self.cli("list")[0]["id"]
        self.cli("decide", key, "DORMANT", "REVIEW", "Reassess gaps")
        self.assertEqual(self.apply(rows), 0)
        self.assertEqual(self.cli("verify"), {"verified": 1, "decisions": 2})
        self.assertEqual(self.cli("show", key)["state"], "DORMANT")
        out = self.home / "copy.json"
        self.cli("extract", key, out)
        self.assertEqual(out.read_bytes(), self.a.read_bytes())

    def test_links(self):
        self.save("batch08b/run.x/report.json", dict(
            self.doc, schema="dirac-funding-panel-v1",
            assets={"BTCUSDT": dict(events=3, missing_marks=3, interval_counts={"8": 3})},
            price_sha256={"coverage.json": arc.digest(self.a.read_bytes())}))
        rows = arc.inventory(self.home)
        self.assertFalse(rows[1]["unresolved"])
        self.assertEqual(self.apply(rows), 2)
        self.assertEqual({r["reason"] for r in self.cli("list")}, {"MISSING_MARKS", "PRICE_GAPS"})
        self.assertFalse(self.cli("list", "--graveyard"))
        self.a.unlink()
        self.assertEqual(arc.inventory(self.home)[0]["unresolved"], ["08A"])

    def test_changed_plan(self):
        rows = arc.inventory(self.home)
        with self.assertRaises(ValueError):
            arc.apply(self.db, self.home, rows, "0"*64)
        self.assertFalse(self.cli("strategies"))

    def test_atomic_failure(self):
        b = self.save("batch08a/run.b/coverage.json", dict(self.doc, complete=True))
        rows = arc.inventory(self.home)
        for path in (self.a, b):
            if arc.digest(path.read_bytes()) == rows[-1]["sha256"]:
                path.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.apply(rows)
        self.assertFalse(self.cli("strategies"))

    def test_bad_reports(self):
        for change in (dict(execution_authorized=True), dict(schema="other"),
                       dict(assets={}), dict(start="2025-13")):
            self.a.write_text(json.dumps(dict(self.doc, **change)))
            with self.assertRaises(ValueError):
                arc.inventory(self.home)
        self.a.write_text('{"a":1,"a":2}')
        with self.assertRaisesRegex(ValueError, "duplicate"):
            arc.inventory(self.home)

    def test_missing_or_symlink(self):
        other = self.a.rename(self.home / "other.json")
        with self.assertRaisesRegex(ValueError, "No historical"):
            arc.inventory(self.home)
        self.a.symlink_to(other)
        with self.assertRaisesRegex(ValueError, "unsafe"):
            arc.inventory(self.home)
