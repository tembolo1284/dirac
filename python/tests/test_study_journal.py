import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path

from dirac_research import study_journal as j


def item(mode="model", lag=1, mean="-4"):
    m = dict(mean_bps=mean, support7="ok", holm7="0.01")
    cov = dict(no_payment="1", marked="0", proxy="2", boundary="1", gap="0",
               n="4", usable="3", exact_all="")
    return j.record("ADAUSDT", lag, mode, "a"*40, "b"*64,
                    dict(metrics=dict(model=m), carry=cov))


class JournalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.db = self.home/"source.db"
        j.reg.publish(self.db)

    def run_db(self, *args):
        return j.reg.run(["--db", str(self.db), *args])

    def insert(self, rows):
        return j.register(self.db, rows, sha256(j.manifest(rows)).hexdigest())

    def test_model_vs_exact(self):
        self.assertEqual(item()["state"], "REJECTED")
        self.assertEqual(item("exact")["state"], "INCONCLUSIVE")
        self.assertEqual(item("exact")["reason"], "MISSING_MARKS")
        self.assertIsNone(item("exact")["review"])

    def test_positive_has_no_approval(self):
        self.assertEqual(item(mean="3")["state"], "RESEARCHING")

    def test_support_and_holm(self):
        model = dict(holm7="", mean_bps="-1", support7="ok")
        self.assertEqual(j.classify("model", model, {})[0], "INCONCLUSIVE")
        model["holm7"] = "0.051"
        self.assertEqual(j.classify("model", model, {})[0], "RESEARCHING")

    def test_no_proxy_is_insufficient(self):
        cov = dict(proxy="0", boundary="1", gap="0")
        self.assertEqual(j.classify("exact", {}, cov)[1], "FUNDING_INCOMPLETE")
        cov["boundary"] = "0"
        self.assertEqual(j.classify("exact", {}, cov)[0], "RESEARCHING")

    def test_input_identity(self):
        self.assertEqual(item()["id"], item(mean="2")["id"])
        self.assertEqual(len({item()["id"], item("exact")["id"], item(lag=2)["id"]}), 3)

    def test_later_decision_preserved(self):
        row = item()
        self.insert([row])
        self.run_db("decide", row["id"], "DORMANT", "WAIT", "New sample pending")
        self.assertEqual(self.insert([row])[0], 0)
        self.assertEqual(self.run_db("show", row["id"])["state"], "DORMANT")
        self.assertEqual(self.run_db("verify")["decisions"], 2)

    def test_collision_rolls_back(self):
        self.insert([item()])
        with self.assertRaisesRegex(ValueError, "conflict"):
            self.insert([item("exact"), item(mean="-3")])
        self.assertEqual(self.run_db("verify")["verified"], 1)

    def test_duplicate_fingerprint(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.insert([item(), dict(item(), id="renamed")])
        self.assertEqual(self.run_db("verify")["verified"], 0)

    def test_wrong_pin(self):
        with self.assertRaisesRegex(ValueError, "plan changed"):
            j.register(self.db, [item()], "0"*64)
        self.assertEqual(self.run_db("strategies"), [])

    def test_isolated_preview(self):
        out = self.home/"preview"
        before = self.db.read_bytes()
        with redirect_stdout(io.StringIO()):
            j.preview(self.db, out, [item(), item("exact")])
        self.assertEqual(before, self.db.read_bytes())
        db = ["--db", str(out/"preview.sqlite3")]
        self.assertEqual(len(j.reg.run(db+["list", "--graveyard"])), 1)
        spec = out/"specs"/(item()["fingerprint"]+".json")
        result = j.reg.run(db+["preflight", "--strategy", "alias", "--revision", "a"*40,
                               "--spec", str(spec)])
        self.assertEqual(result["status"], "DUPLICATE")
        path = self.home/"evidence.json"
        j.reg.run(db+["extract", item()["id"], str(path)])
        self.assertEqual(json.loads(path.read_bytes()), item())
        with self.assertRaises(FileExistsError):
            j.preview(self.db, out, [item()])
