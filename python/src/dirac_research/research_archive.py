"""Offline inventory and transactional registration of historical evidence."""
import argparse
import json
import re
import sqlite3
import subprocess
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from . import research_registry as reg
from .history import month_bounds
from .history_audit import _unique

# Batch release references. A legacy report cannot prove which checkout produced it.
BATCHES = {
    "03": ("multi-asset", "4e3fb45", "history/batch03.*/report.json"),
    "04": ("convergence", "b3cb558", "convergence/run.*/report.json"),
    "05": ("markouts", "a8c47f4", "markouts/run.*/report.json"),
    "06": ("attribution", "8113257", "attribution/run.*/report.json"),
    "07": ("exits", "3453611", "exits/run.*/report.json"),
    "08A": ("panel", "bc9a32b", "batch08a/run.*/coverage.json"),
    "08B": ("funding-panel", "8074738", "batch08b/run.*/report.json"),
}
PARENTS = {"05": ("03", "04"), "06": ("03", "04", "05"), "07": ("03", "04")}
REASONS = {"03": "DESCRIPTIVE", "04": "CONVERGENCE_ONLY", "05": "PRICE_ONLY",
           "06": "REVIEW_REQUIRED", "07": "REVIEW_REQUIRED",
           "08A": "PRICE_AUDIT", "08B": "FUNDING_AUDIT"}


def release(batch):
    ref = BATCHES[batch][1] + "^{commit}"
    return subprocess.check_output(["git", "rev-parse", "--verify", ref], text=True).strip()


def digest(data):
    return sha256(data).hexdigest()


def describe(batch, doc):
    check = reg.require
    schema = "dirac-" + BATCHES[batch][0] + "-v1"
    check(doc["schema"] == schema, "unexpected schema")
    check(doc["execution_authorized"] is False and
          doc.get("trade_recommendations", False) is False and
          doc.get("portfolio_pnl", False) is False, "unexpected report flags")
    check(month_bounds(doc["start"])[0] <= month_bounds(doc["end"])[0], "reversed dates")
    key = "assets" if batch in ("03", "08A", "08B") else "series"
    rows = doc[key]
    check(isinstance(rows, dict) and rows and all(isinstance(v, dict) and v
          for v in rows.values()), "empty report")
    fields_needed = {"03": ("premium", "inputs_sha256"), "08A": ("totals", "inputs_sha256"),
                     "08B": ("events", "missing_marks", "interval_counts")}
    if batch in fields_needed:
        for v in rows.values():
            check(all(k in v for k in fields_needed[batch]), "missing asset fields")
    else:
        check("z_threshold" in doc and "horizon_hours" in doc, "missing study settings")
        check(all(set(v) <= {"test", "train", "research"} for v in rows.values()), "bad phase")
    refs = {b: doc[f"batch{b}_sha256"] for b in PARENTS.get(batch, ())}
    state, reason = "RESEARCHING", REASONS[batch]
    if batch == "08A":
        check(type(doc["complete"]) is bool, "missing coverage flag")
        if not doc["complete"]:
            state, reason = "INCONCLUSIVE", "PRICE_GAPS"
    if batch == "08B":
        refs["08A"] = doc["price_sha256"]["coverage.json"]
    if batch in ("06", "07", "08B"):
        audits = rows if batch == "08B" else doc["audits"]
        check(isinstance(audits, dict) and audits, "missing funding audit")
        check(all(isinstance(v, dict) and type(v.get("missing_marks", 0)) is int
                  and v.get("missing_marks", 0) >= 0 for v in audits.values()), "bad mark counts")
        if any(v.get("missing_marks", 0) > 0 for v in audits.values()):
            state, reason = "INCONCLUSIVE", "MISSING_MARKS"
        elif any(v.get("status") != "complete" for v in audits.values()) and batch != "08B":
            state, reason = "INCONCLUSIVE", "FUNDING_INCOMPLETE"
    check(all(re.fullmatch("[0-9a-f]{64}", h) for h in refs.values()), "bad source digest")
    fields = ("schema", "start", "end", "split_utc", "z_threshold", "lookback_hours",
              "horizon_hours", "lag_hours", "costs_bps", "stop_bps", "held_months")
    return dict(batch=batch, state=state, reason=reason, references=refs,
                fields={k: doc[k] for k in fields if k in doc}, series=sorted(rows))


def inventory(home):
    roots = [home / "rust-workspace/dirac"]
    roots += sorted(home.glob("dirac-batch0[3-8]*"))
    records = {}
    for batch, (_, _, pattern) in BATCHES.items():
        bases = [home / "dirac-data"] if batch.startswith("08") else [r / "artifacts" for r in roots]
        for base in bases:
            for path in sorted(base.glob(pattern)):
                try:
                    reg.require(path.resolve() == path and path.is_file(), "unsafe report path")
                    with path.open("rb") as stream:
                        raw = stream.read(reg.LIMIT + 1)
                    reg.require(0 < len(raw) <= reg.LIMIT, "empty or oversized report")
                    h = digest(raw)
                    if h not in records:
                        doc = json.loads(raw, object_pairs_hook=_unique)
                        json.dumps(doc, allow_nan=False)
                        row = describe(batch, doc)
                        row.update(sha256=h, revision=release(batch), sources=[])
                        records[h] = row
                    reg.require(records[h]["batch"] == batch, "conflicting report type")
                    records[h]["sources"].append(str(path.relative_to(home)))
                except (KeyError, ValueError, TypeError, AttributeError, OSError) as exc:
                    raise ValueError(f"{path}: {exc}") from exc
    reg.require(records, "No historical reports found")
    for row in records.values():
        row["unresolved"] = [b for b, h in row["references"].items()
                             if records.get(h, {}).get("batch") != b]
    return sorted(records.values(), key=lambda r: (r["batch"], r["sha256"]))


def manifest(rows):
    return (json.dumps(rows, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def register(db, home, row):
    b, h = row["batch"], row["sha256"]
    name, key = "archive-" + b, f"ARCH-{b}-{h}"
    title = "Evidence only. Historical Dirac Batch " + b
    meta = dict(row["fields"], report_sha256=h, references=row["references"],
                revision_role="batch_release_reference", producer_revision=None)
    params = reg.parameters(json.dumps(meta))
    prior = db.execute("SELECT hypothesis FROM strategy WHERE name=?", (name,)).fetchone()
    if prior is None:
        reg.write(db, SimpleNamespace(cmd="strategy", strategy=name, hypothesis=title))
    else:
        reg.require(prior[0] == title, f"Strategy collision {name}")
    old = db.execute("SELECT strategy,digest,revision,params FROM experiment WHERE id=?", (key,)).fetchone()
    if old:
        reg.require(tuple(old) == (name, h, row["revision"], params), f"Conflict {key}")
        return 0
    reg.write(db, SimpleNamespace(
        cmd="record", id=key, strategy=name, parent=None, revision=row["revision"],
        params=params, spec=None, evidence=home / row["sources"][0], state=row["state"],
        reason=row["reason"], note=f"Archive {b} {meta['start']} to {meta['end']}. Review before use.",
        review=None, condition="Review original inputs and coverage before drawing conclusions"))
    actual = db.execute("SELECT digest FROM experiment WHERE id=?", (key,)).fetchone()[0]
    reg.require(actual == h, "Report changed during import")
    return 1


def apply(dbfile, home, rows, expected):
    reg.require(digest(manifest(rows)) == expected, "Inventory changed. Review a new plan.")
    uri = dbfile.absolute().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        reg.verify(db)
        added = sum(register(db, home, row) for row in rows)
        reg.verify(db)
        return added


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plan", type=Path)
    p.add_argument("--db", type=Path)
    p.add_argument("--apply")
    a = p.parse_args()
    if (a.db is None) != (a.apply is None) or (a.plan and a.db):
        p.error("Use --plan FILE or --db DATABASE --apply PLAN_SHA256")
    home = Path.home().resolve()
    rows = inventory(home)
    raw = manifest(rows)
    if a.db:
        n = apply(a.db, home, rows, a.apply)
        print("Added", n, "already archived", len(rows)-n)
        return
    if a.plan:
        with a.plan.open("xb") as dest:
            dest.write(raw)
    for batch in BATCHES:
        group = [r for r in rows if r["batch"] == batch]
        print(batch, "files", sum(len(r["sources"]) for r in group), "unique", len(group),
              "unresolved links", sum(len(r["unresolved"]) for r in group),
              sorted({r["reason"] for r in group}) or ["NOT_FOUND"])
    print("Plan SHA256", digest(raw))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Archive stopped: {exc}") from exc
