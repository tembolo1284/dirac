import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from dirac_research import research_registry as reg


class RegistryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "test ?#.db"
        self.file = self.root / "report.json"
        self.file.write_bytes(b'{"gross":0.3}\n')
        self.run_cli("init")
        self.run_cli("strategy", "rv", "Convergence after costs")

    def run_cli(self, *args):
        return reg.run(["--db", str(self.db), *map(str, args)])

    def record(self, key="A", *flags, params='{"z":2}'):
        self.run_cli("record", key, "REJECTED", "COSTS", "Synthetic test",
                     "--strategy", "rv", "--revision", "a" * 64,
                     "--params", params, "--evidence", self.file, *flags)

    def test_current_and_history(self):
        self.record("A", "--review", "2028-02-29")
        self.assertFalse(self.run_cli("list", "--due", "2028-02-28"))
        self.assertEqual(len(self.run_cli("list", "--due", "2028-02-29",
                                          "--search", "CONVERGENCE", "--graveyard")), 1)
        self.run_cli("decide", "A", "INCONCLUSIVE", "MISSING_MARKS", "Rechecking",
                     "--condition", "Marks restored")
        self.assertFalse(self.run_cli("list", "--graveyard"))
        self.assertFalse(self.run_cli("list", "--due", "2030-01-01"))
        self.assertEqual(self.run_cli("list", "--reason", "MISSING_MARKS")[0]["id"], "A")
        row = self.run_cli("show", "A")
        self.assertEqual([d["state"] for d in row["history"]], ["REJECTED", "INCONCLUSIVE"])
        self.assertEqual(row["params"], {"z": 2})

    def test_lineage(self):
        self.record()
        self.record("B", "--parent", "A")
        self.assertEqual(self.run_cli("show", "A")["children"], ["B"])
        self.assertEqual(self.run_cli("show", "B")["parent"], "A")
        self.run_cli("strategy", "other", "Another idea")
        with self.assertRaises(sqlite3.IntegrityError):
            self.record("C", "--strategy", "other", "--parent", "A")
        for parent in ("C", "unknown"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.record("C", "--parent", parent)

    def test_duplicate_and_orphan(self):
        self.record()
        with self.assertRaises(sqlite3.IntegrityError):
            self.record()
        with self.assertRaises(sqlite3.IntegrityError):
            self.run_cli("decide", "Z", "DORMANT", "COSTS", "Hold")
        self.assertEqual(self.run_cli("verify"), {"verified": 1, "decisions": 1})

    def test_atomic_record(self):
        self.assertEqual(self.run_cli("strategies")[0]["name"], "rv")
        with patch.object(reg, "now", return_value=None), self.assertRaises(sqlite3.IntegrityError):
            self.record()
        with closing(sqlite3.connect(self.db)) as db:
            self.assertFalse(db.execute("SELECT * FROM experiment").fetchall())

    def test_guards(self):
        self.record()
        with closing(sqlite3.connect(self.db)) as db:
            for table in ("experiment", "strategy", "decision"):
                for sql in ("DELETE FROM ", "INSERT OR REPLACE INTO "):
                    suffix = "" if sql.startswith("DELETE") else " SELECT * FROM " + table
                    with self.assertRaises(sqlite3.IntegrityError):
                        db.execute(sql + table + suffix)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE decision SET state='PROMISING'")

    def test_bad_input(self):
        for raw in ("[]", '{"x":NaN}', '{"x":1,"x":2}', '{"x":1e999}'):
            with self.assertRaises(ValueError):
                self.record(params=raw)
        with self.assertRaises(ValueError):
            reg.day("2027-02-29")
        self.file.write_bytes(b"")
        with self.assertRaises(ValueError):
            self.record()
        self.assertFalse(self.run_cli("list"))

    def test_backup_and_extract(self):
        self.record()
        raw = self.file.read_bytes()
        self.file.unlink()
        target = self.root / "copy.db"
        self.run_cli("backup", target)
        with self.assertRaises(FileExistsError):
            self.run_cli("backup", target)
        self.db = target
        self.assertEqual(self.run_cli("verify")["verified"], 1)
        self.run_cli("extract", "A", self.file)
        self.assertEqual(self.file.read_bytes(), raw)
        with self.assertRaises(FileExistsError):
            self.run_cli("extract", "A", self.file)

    def test_damage(self):
        self.record()
        with closing(sqlite3.connect(self.db)) as db, db:
            sql = db.execute("SELECT sql FROM sqlite_master WHERE name='lock_experiment_UPDATE'").fetchone()[0]
            db.execute("DROP TRIGGER lock_experiment_UPDATE")
            with self.assertRaises(ValueError):
                self.run_cli("verify")
            db.execute("UPDATE experiment SET evidence=x'00'")
            db.execute(sql)
        with self.assertRaisesRegex(ValueError, "Evidence mismatch"):
            self.run_cli("verify")
        with self.assertRaises(ValueError):
            self.run_cli("backup", self.root / "bad.db")
        self.assertFalse((self.root / "bad.db").exists())

    def test_init_and_missing_path(self):
        with self.assertRaises(FileExistsError):
            self.run_cli("init")
        self.db = self.root / "missing"
        with self.assertRaises(sqlite3.OperationalError):
            self.run_cli("list")
        self.assertFalse(self.db.exists())
