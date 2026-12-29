"""Create an isolated journal preview for the frozen 09D study."""
import argparse
import csv
import sqlite3
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from decimal import Decimal as D, localcontext
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from . import fingerprints as fp, research_registry as reg, robustness as b
from . import carry_sensitivity as c, regimes as r, walk_forward as w
from .funding_panel import require
from .history import sha256 as file_hash
from .universe import pinned

STRATEGY = "delayed-premium-walk"
HYPOTHESIS = "Delayed premium convergence earns positive mean net bps per event."
REVIEW = "2027-06-28"


def encode(x):
    return (fp.encode(x)+"\n").encode()


def classify(mode, model, coverage):
    if mode == "exact":
        if int(coverage["proxy"]):
            return "INCONCLUSIVE", "MISSING_MARKS"
        if int(coverage["boundary"]) or int(coverage["gap"]):
            return "INCONCLUSIVE", "FUNDING_INCOMPLETE"
        return "RESEARCHING", "FULL_COVERAGE_REVIEW"
    require(mode == "model", "unknown mode")
    if not model["holm7"]:
        return "INCONCLUSIVE", "LIMITED_SUPPORT"
    p = D(model["holm7"])
    require(0 <= p <= 1 and model["support7"] == "ok", "invalid test")
    if p <= D(".05") and D(model["mean_bps"]) < 0:
        return "REJECTED", "NEGATIVE_MODELED_NET_RETURN"
    return "RESEARCHING", "REVIEW_REQUIRED"


def record(series, lag, mode, revision, window, evidence):
    spec = dict(schema=fp.SCHEMA, method="premium-walk-v1",
                legs=[s+":"+k for s in series.split("-") for k in ("spot", "perpetual")],
                dataset_sha256=window, start="2023-04-01", split="2024-04-01",
                end_exclusive="2026-01-01", lookback_hours=24,
                entry=dict(lag_hours=lag, z_grid=list(w.ZS), retain_early=True),
                exit=dict(hold_grid_hours=list(w.HOLDS), horizon_hours=24),
                costs_bps=dict(fee_per_fill=1, finance_annual=500, borrow_annual=800,
                               capital_annual=80),
                settings=dict(train_months=12, test_months=3, min_train=w.MIN_TRAIN,
                              selection="max train fee1 then shortest hold then lowest z",
                              funding="usable_hour_open_proxy" if mode == "model" else "full_exact",
                              calendar="UTC", basis="ACT/365", tolerance_ms=5000))
    keys = fp.identity(STRATEGY, revision, fp.encode(spec))
    key = f'WF09-{mode[0].upper()}-{series}-{lag}h-{keys["fingerprint"]}'
    model, cov = evidence["metrics"]["model"], evidence["carry"]
    state, reason = classify(mode, model, cov)
    if mode == "model":
        note = (f'{series} lag {lag}h modeled net {model["mean_bps"] or "n/a"} bps. '
                f'Holm {model["holm7"] or "n/a"}. Usable {cov["usable"]}/{cov["n"]}. '
                f'Proxy {cov["proxy"]}. Exploratory.')
        condition = "Reassess on fresh quarters or materially changed costs or entry rules."
    else:
        n = int(cov["no_payment"])+int(cov["marked"])
        note = (f'{series} lag {lag}h exact funding coverage {n}/{cov["n"]}. '
                f'Full-sample net {cov["exact_all"] or "unavailable"}.')
        condition = "Verify payment marks, timing and coverage for every selected event."
    return dict(id=key, revision=revision, strategy=STRATEGY, spec=spec, **keys,
                mode=mode, series=series, lag=lag, state=state, reason=reason, note=note,
                review=REVIEW if mode == "model" else None, condition=condition,
                evidence=evidence)


def build(carry, robust, pin, revision):
    doc = pinned(robust/"report.json", pin)
    require(doc["schema"] == "dirac-robustness-v1" and doc["planned"] == 42
            and doc["exploratory"] is True and doc["alpha"] == "0.05", "wrong study")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)/"replay"
        with localcontext(prec=50):
            b.study(carry, doc["carry_sha256"], out)
        require(file_hash(out/"report.json") == pin, "09D replay mismatch")
    src = pinned(carry/"report.json", doc["carry_sha256"])
    fields = w.EVENTS.split()[:10] + c.FIELDS
    events = r.read_csv(carry/"attributed.csv", src["files"]["attributed.csv"], " ".join(fields))
    choices = {}
    for e in events:
        key = e["series"], int(e["lag"]), int(e["fold"])
        choices[key] = dict(z=int(e["z"]), hold_hours=int(e["hold"]))
    header = ["series", "lag", "group", *c.summarize([])]
    table = r.read_csv(carry/"summary.csv", src["files"]["summary.csv"], " ".join(header))
    costs = {(v["series"], int(v["lag"])): v for v in table if v["group"] == "selected"}
    stats = defaultdict(dict)
    quarters = defaultdict(list)
    for name in ("robustness.csv", "quarters.csv"):
        path = robust/name
        data = path.read_bytes()
        require(sha256(data).hexdigest() == doc["files"][name], "09D CSV changed")
        for row in csv.DictReader(data.decode().splitlines()):
            key = row["series"], int(row["lag"])
            if name == "robustness.csv":
                stats[key][row["track"]] = row
            else:
                quarters[key].append(row)
    entries = []
    for s in b.SERIES:
        for lag in w.LAGS:
            k = s, lag
            selected = [choices[s, lag, f] for f in range(1, 8)]
            evidence = dict(robustness_sha256=pin, report=doc, window_sha256=src["window_sha256"],
                            choices=selected, carry=costs[k], metrics=stats[k], quarters=quarters[k])
            for mode in ("model", "exact"):
                entries.append(record(s, lag, mode, revision, src["window_sha256"], evidence))
    return entries


def manifest(entries):
    return encode(dict(schema="dirac-journal-v1", hypothesis=HYPOTHESIS, entries=entries))


def add(db, row, folder):
    key = row["id"]
    params = reg.parameters(fp.encode(row["spec"]))
    raw = encode(row)
    digest = sha256(raw).hexdigest()
    old = db.execute("SELECT strategy,revision,params,digest FROM experiment WHERE id=?",
                     (key,)).fetchone()
    if old:
        require(tuple(old) == (STRATEGY, row["revision"], params, digest), f"conflict {key}")
        return 0
    path = folder/(digest+".json")
    path.write_bytes(raw)
    fields = {k: row[k] for k in ("id", "revision", "strategy", "state", "reason",
                                  "note", "condition", "review")}
    reg.write(db, SimpleNamespace(cmd="record", spec=None, params=params, evidence=path,
                                  parent=None, **fields))
    actual = db.execute("SELECT digest FROM experiment WHERE id=?", (key,)).fetchone()[0]
    require(actual == digest, "evidence changed")
    return 1


def register(path, entries, pin):
    require(sha256(manifest(entries)).hexdigest() == pin, "plan changed")
    uri = path.absolute().as_uri()+"?mode=rw"
    with tempfile.TemporaryDirectory() as tmp, closing(sqlite3.connect(uri, uri=True)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        reg.verify(db)
        old = db.execute("SELECT hypothesis FROM strategy WHERE name=?", (STRATEGY,)).fetchone()
        if old:
            require(old[0] == HYPOTHESIS, "strategy collision")
        else:
            reg.write(db, SimpleNamespace(cmd="strategy", strategy=STRATEGY, hypothesis=HYPOTHESIS))
        count = sum(add(db, row, Path(tmp)) for row in entries)
        return count, reg.verify(db)


def preview(source, out, entries):
    out.mkdir(mode=0o700)
    db = out/"preview.sqlite3"
    before = reg.run(["--db", str(source), "backup", str(db)])
    raw = manifest(entries)
    pin = sha256(raw).hexdigest()
    (out/"plan.json").write_bytes(raw)
    specs = out/"specs"
    specs.mkdir()
    for row in entries:
        name = row["fingerprint"]
        require(name == fp.identity(STRATEGY, row["revision"], fp.encode(row["spec"]))["fingerprint"],
                "bad fingerprint")
        (specs/(name+".json")).write_bytes(encode(row["spec"]))
    keys = "id series lag mode state reason note review condition fingerprint".split()
    r.write_csv(out/"index.csv", keys, [[v[k] for k in keys] for v in entries])
    added, counts = register(db, entries, pin)
    require(register(db, entries, pin) == (0, counts), "repeat changed journal")
    require(all(counts[k] == before[k]+added for k in counts), "unexpected count")
    print("Plan SHA256", pin)
    for group, n in sorted(Counter((e["mode"], e["state"], e["reason"]) for e in entries).items()):
        print(*group, n)
    print("Previous", before["verified"], "added", added, "repeat added 0", counts)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("carry", "robust", "out"):
        p.add_argument("--"+k, type=Path, required=True)
    p.add_argument("--sha256", required=True)
    p.add_argument("--revision", required=True)
    a = p.parse_args()
    preview(reg.DEFAULT, a.out, build(a.carry, a.robust, a.sha256, a.revision))
