"""Offline Dirac experiment journal. No execution or approval authority."""
import argparse
import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from datetime import date, datetime, timezone
from hashlib import sha256
from pathlib import Path

from . import fingerprints as fp

DEFAULT = Path.home() / "dirac-data/research/registry.sqlite3"
CLOSED = ("REJECTED", "DORMANT", "RETIRED", "INVALIDATED")
STATES = CLOSED + ("PROPOSED", "RESEARCHING", "INCONCLUSIVE", "PROMISING", "PAPER_APPROVED")
LIMIT = 16 * 1024 * 1024
SCHEMA = f"""
PRAGMA user_version=1;
CREATE TABLE strategy(
    name TEXT NOT NULL PRIMARY KEY, hypothesis TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE experiment(
    id TEXT NOT NULL PRIMARY KEY, strategy TEXT NOT NULL REFERENCES strategy(name),
    parent TEXT, revision TEXT NOT NULL, params TEXT NOT NULL,
    filename TEXT NOT NULL, digest TEXT NOT NULL, evidence BLOB NOT NULL,
    UNIQUE(id,strategy), CHECK(parent IS NULL OR parent<>id),
    FOREIGN KEY(parent,strategy) REFERENCES experiment(id,strategy));
CREATE TABLE decision(
    seq INTEGER PRIMARY KEY, trial TEXT NOT NULL REFERENCES experiment(id),
    at TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN {STATES}),
    reason TEXT NOT NULL, note TEXT NOT NULL, review TEXT, condition TEXT);
CREATE INDEX history ON decision(trial,seq);
CREATE VIEW latest AS
    SELECT e.id,e.strategy,e.parent,e.revision,e.params,e.filename,e.digest,
           s.hypothesis,d.seq,d.at,d.state,d.reason,d.note,d.review,d.condition
    FROM experiment e JOIN strategy s ON e.strategy=s.name
    JOIN decision d ON d.seq=(SELECT max(seq) FROM decision WHERE trial=e.id);
"""
for table, key in (("strategy", "name"), ("experiment", "id"), ("decision", "seq")):
    for op in ("UPDATE", "DELETE", "INSERT"):
        guard = ""
        if op == "INSERT":
            guard = f"WHEN EXISTS(SELECT 1 FROM {table} WHERE {key}=NEW.{key})"
        SCHEMA += f"""CREATE TRIGGER lock_{table}_{op} BEFORE {op} ON {table}
            {guard} BEGIN SELECT RAISE(ABORT,'append only or duplicate key'); END;
"""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def now():
    return datetime.now(timezone.utc).isoformat()


def day(value):
    require(date.fromisoformat(value).isoformat() == value, "Use YYYY-MM-DD")
    return value


def parameters(raw):
    def unique(items):
        require(len(dict(items)) == len(items), "Duplicate JSON key")
        return dict(items)

    obj = json.loads(raw, object_pairs_hook=unique, parse_float=fp.number)
    require(isinstance(obj, dict), "Parameters must be a JSON object")
    return json.dumps(obj, allow_nan=False, sort_keys=True, separators=(",", ":"))


def check_schema(db):
    sql = "SELECT type,name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name"
    with closing(sqlite3.connect(":memory:")) as ref:
        ref.executescript(SCHEMA)
        require(db.execute("PRAGMA user_version").fetchone()[0] == 1 and
                list(map(tuple, db.execute(sql))) == list(ref.execute(sql)),
                "Unexpected registry schema or missing protections")


def verify(db):
    check_schema(db)
    require([r[0] for r in db.execute("PRAGMA integrity_check")] == ["ok"], "Integrity error")
    require(not db.execute("PRAGMA foreign_key_check").fetchone(), "Broken reference")
    n = 0
    for key, digest, data in db.execute("SELECT id,digest,evidence FROM experiment"):
        require(sha256(data).hexdigest() == digest, f"Evidence mismatch for {key}")
        n += 1
    require(db.execute("SELECT count(*) FROM latest").fetchone()[0] == n, "Missing decision")
    for (value,) in db.execute("SELECT review FROM decision WHERE review IS NOT NULL"):
        day(value)
    return {"verified": n, "decisions": db.execute("SELECT count(*) FROM decision").fetchone()[0]}


def publish(path, source=None):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp) / "registry.db"
        with closing(sqlite3.connect(stage)) as dest:
            if source is None:
                dest.executescript(SCHEMA)
            else:
                source.backup(dest)
            counts = verify(dest)
        stage.chmod(0o600)
        os.link(stage, path)  # Atomic publication, refuses any existing destination.
    return {"path": str(path), **counts}


def inputs(s):
    s.add_argument("--strategy", required=True)
    s.add_argument("--revision", required=True)
    source = s.add_mutually_exclusive_group(required=True)
    source.add_argument("--params")
    source.add_argument("--spec", type=Path)


def candidate(a):
    if a.spec is None:
        return parameters(a.params)
    raw = parameters(a.spec.read_text(encoding="utf-8"))
    require(json.loads(raw).get("schema") == fp.SCHEMA, f"Expected {fp.SCHEMA}")
    return raw


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, default=DEFAULT)
    sub = p.add_subparsers(dest="cmd", required=True)
    inputs(sub.add_parser("preflight"))
    sub.add_parser("init")
    sub.add_parser("strategies")
    sub.add_parser("verify")
    sub.add_parser("backup").add_argument("target", type=Path)
    s = sub.add_parser("strategy")
    s.add_argument("strategy")
    s.add_argument("hypothesis")
    for name in ("record", "decide", "show", "extract"):
        s = sub.add_parser(name)
        s.add_argument("id")
        if name == "extract":
            s.add_argument("target", type=Path)
        if name == "record":
            inputs(s)
            s.add_argument("--parent")
            s.add_argument("--evidence", type=Path, required=True)
        if name in ("record", "decide"):
            s.add_argument("state", choices=STATES)
            s.add_argument("reason")
            s.add_argument("note")
            s.add_argument("--review", type=day)
            s.add_argument("--condition")
    s = sub.add_parser("list")
    s.add_argument("--graveyard", action="store_true")
    s.add_argument("--due", nargs="?", const=datetime.now(timezone.utc).date().isoformat(), type=day)
    s.add_argument("--state", choices=STATES)
    s.add_argument("--reason")
    s.add_argument("--search", default="")
    return p


def write(db, a):
    for k in ("strategy", "id", "parent"):
        v = getattr(a, k, None)
        if v is not None:
            require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", v), f"Bad {k}")
    if a.cmd == "strategy":
        require(a.hypothesis.strip(), "Missing hypothesis")
        db.execute("INSERT INTO strategy VALUES(?,?,?)", (a.strategy, a.hypothesis, now()))
        return {"strategy": a.strategy}
    require(re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", a.reason), "Use an uppercase reason code")
    require(a.note.strip() and (a.condition is None or a.condition.strip()), "Empty note or condition")
    match = {}
    if a.cmd == "record":
        raw = candidate(a)
        match = fp.guard(db, a, raw)
        require(a.evidence.is_file(), "Expected an evidence file")
        with a.evidence.open("rb") as src:
            data = src.read(LIMIT + 1)
        require(0 < len(data) <= LIMIT, "Expected nonempty evidence up to 16 MiB")
        db.execute("INSERT INTO experiment VALUES(?,?,?,?,?,?,?,?)",
                   (a.id, a.strategy, a.parent, a.revision, raw,
                    a.evidence.name, sha256(data).hexdigest(), data))
    cur = db.execute("INSERT INTO decision VALUES(NULL,?,?,?,?,?,?,?)",
                     (a.id, now(), a.state, a.reason, a.note, a.review, a.condition))
    return {**match, "id": a.id, "state": a.state, "seq": cur.lastrowid}


def read(db, a):
    if a.cmd == "preflight":
        return fp.compare(db, a.strategy, a.revision, candidate(a))
    if a.cmd == "strategies":
        return [dict(r) for r in db.execute("SELECT * FROM strategy ORDER BY name")]
    if a.cmd == "list":
        rows = []
        for r in db.execute("SELECT * FROM latest ORDER BY seq DESC"):
            if a.graveyard and r["state"] not in CLOSED:
                continue
            if a.due and (not r["review"] or r["review"] > a.due):
                continue
            if (a.state and r["state"] != a.state) or (a.reason and r["reason"] != a.reason):
                continue
            if any(a.search.casefold() in str(x).casefold() for x in r if x is not None):
                rows.append({k: r[k] for k in ("id", "strategy", "state", "reason", "review", "condition")})
        return rows
    r = db.execute("SELECT * FROM latest WHERE id=?", (a.id,)).fetchone()
    require(r, "Unknown experiment")
    if a.cmd == "extract":
        data = db.execute("SELECT evidence FROM experiment WHERE id=?", (a.id,)).fetchone()[0]
        require(sha256(data).hexdigest() == r["digest"], "Evidence mismatch")
        with a.target.open("xb") as dest:
            dest.write(data)
        return {"file": str(a.target), "sha256": r["digest"]}
    log = db.execute("SELECT * FROM decision WHERE trial=? ORDER BY seq", (a.id,))
    children = db.execute("SELECT id FROM experiment WHERE parent=? ORDER BY id", (a.id,))
    keys = fp.identity(r["strategy"], r["revision"], r["params"])
    return {**dict(r), **keys, "params": json.loads(r["params"]), "children": [x[0] for x in children],
            "history": [dict(x) for x in log]}


def run(argv=None):
    a = parser().parse_args(argv)
    if a.cmd == "init":
        return publish(a.db)
    writing = a.cmd in ("strategy", "record", "decide")
    uri = a.db.absolute().as_uri() + ("?mode=rw" if writing else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        if a.cmd == "backup":
            return publish(a.target, db)
        db.execute("BEGIN IMMEDIATE" if writing else "BEGIN")
        if a.cmd == "verify":
            return verify(db)
        check_schema(db)
        return write(db, a) if writing else read(db, a)


if __name__ == "__main__":
    try:
        print(json.dumps(run(), indent=2, sort_keys=True))
    except (OSError, sqlite3.Error, ValueError) as exc:
        raise SystemExit(f"Registry error: {exc}") from exc
