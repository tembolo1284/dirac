"""09F. Compare holding rules on the same frozen entries within each lag."""
import argparse
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from decimal import Decimal as D, localcontext
from hashlib import sha256
from pathlib import Path

from . import carry_sensitivity as c, regimes as r, robustness as b
from . import research_registry as reg, study_journal as j, walk_forward as w
from .funding_panel import require
from .history import sha256 as digest
from .history_panel import save

RULES = ("selected", *w.HOLDS)


def evidence(path, pin):
    frozen = {}
    with closing(sqlite3.connect(path.absolute().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        reg.verify(db)
        sql = """SELECT e.id,e.revision,e.params,e.evidence,d.state,d.reason
                 FROM experiment e JOIN decision d ON e.id=d.trial
                 WHERE e.strategy=? AND e.id GLOB 'WF09-*'
                 AND d.seq=(SELECT min(seq) FROM decision WHERE trial=e.id)"""
        for key, rev, params, raw, state, reason in db.execute(sql, (j.STRATEGY,)):
            row = json.loads(raw)
            token = row["series"], row["lag"], row["mode"]
            require(token not in frozen and key == row["id"] and rev == row["revision"]
                    and json.loads(params) == row["spec"] and raw == j.encode(row)
                    and (state, reason) == (row["state"], row["reason"]), "journal conflict")
            frozen[token] = row
    keys = [(s, lag, m) for s in b.SERIES for lag in w.LAGS for m in ("model", "exact")]
    require(set(frozen) == set(keys), "missing or extra 09E evidence")
    ordered = [frozen[k] for k in keys]
    require(sha256(j.manifest(ordered)).hexdigest() == pin, "09E plan mismatch")
    return ordered[0]["evidence"]


def matched(trials):
    require(set(trials) == set(w.HOLDS), "incomplete hold grid")
    return all(x.get("net1") is not None for x in trials.values())


def verify_summary(stats, prior):
    for field, value in stats.items():
        ok = prior[field] == "" if value is None else D(prior[field]) == value
        require(ok, "09C mismatch in "+field)


def compare(pairs, rule):
    selected = [x["selected"] for x in pairs]
    test = [x[rule] for x in pairs]
    stats = c.summarize(test)
    require(stats["usable"] == len(test), "unmatched observation")
    delta = [x["net1"]-y["net1"] for x, y in zip(test, selected, strict=True)]
    price = sum(x["gross"]-x["turnover"] for x in test)
    extra = dict(price1=price/len(test) if test else None,
                 delta1=sum(delta)/len(delta) if delta else None,
                 better=sum(v > 0 for v in delta), tied=sum(v == 0 for v in delta),
                 worse=sum(v < 0 for v in delta))
    return stats, extra


def sweep(rows, books, feeds, prior):
    spots = {s: v[0] for s, v in books.items()}
    buckets, ledger = defaultdict(list), []
    fields = w.EVENTS.split()[:10]
    for row, old in zip(rows, prior, strict=True):
        require(all(row[k] == old[k] for k in fields), "event identity changed")
        trials = {h: c.evaluate(row, h, books, spots, feeds)[0] for h in w.HOLDS}
        choice = trials[int(row["hold"])]
        require(choice["status"] == old["status"], "status changed")
        verify_summary({k: choice.get(k) for k in c.FIELDS[1:]}, old)
        keep = matched(trials)
        ledger.append([*(row[k] for k in fields), keep,
                       *(v for x in trials.values() for v in (x["status"], x.get("net1")))])
        if keep:
            trials["selected"] = choice
            lag = int(row["lag"])
            for scope in (row["series"], "ALL"):
                buckets[scope, lag, 0].append(trials)
                buckets[scope, lag, int(row["fold"])].append(trials)
    return buckets, fields+["matched"]+[f"{k}_{h}h" for h in w.HOLDS
                                      for k in ("status", "net1")], ledger


def study(panel, walk, regimes, carry, pin, out):
    require(not out.exists(), "output already exists")
    ev = evidence(reg.DEFAULT, pin)
    carry_pin = ev["report"]["carry_sha256"]
    groups, table, src = b.load(carry, carry_pin)
    rows, books, feeds, window = c.inputs(panel, walk, regimes, src["regimes_sha256"])
    require(window == src["window_sha256"] == ev["window_sha256"], "window mismatch")
    prior = r.read_csv(carry/"attributed.csv", src["files"]["attributed.csv"],
                       " ".join(w.EVENTS.split()[:10]+c.FIELDS))
    buckets, header, ledger = sweep(rows, books, feeds, prior)
    refs = {(v["series"], int(v["lag"]), v["group"]): v for v in table}
    require(len(refs) == len(table), "duplicate 09C summary")
    totals, quarters, coverage = [], [], {}
    print("lag rule matched total noPay marked proxy price1 net0 net1 delta1 stress1 exactMatched")
    for s, lag in sorted(groups):
        full = c.summarize(groups[s, lag])
        if s == "ALL":
            coverage[lag] = dict(full, price1=sum(x["price"] for x in groups[s, lag])/full["n"])
        for fold in range(len(w.folds())+1):
            pairs = buckets[s, lag, fold]
            total = full["n"] if not fold else sum(x["fold"] == fold for x in groups[s, lag])
            for rule in RULES:
                stats, extra = compare(pairs, rule)
                label = "selected" if rule == "selected" else f"{rule}h"
                if not fold and rule != "selected":
                    ref = refs.get((s, lag, "matched_"+label))
                    require(bool(ref) == bool(pairs), "09C matched cohort changed")
                    if ref:
                        verify_summary(stats, ref)
                record = dict(series=s, lag=lag, fold=fold, rule=label, total=total,
                              excluded=total-len(pairs), **stats, **extra)
                (quarters if fold else totals).append(record)
                if s == "ALL" and not fold:
                    print(lag, label, len(pairs), total, stats["no_payment"], stats["marked"],
                          stats["proxy"], *(b.fmt(record[k]) for k in
                          ("price1", "net0", "net1", "delta1", "stress1", "exact_all")))
    out.mkdir()
    r.write_csv(out/"events.csv", header, ledger)
    for name, data in (("comparison", totals), ("quarters", quarters)):
        r.write_csv(out/(name+".csv"), list(data[0]), [v.values() for v in data])
    save(out/"report.json", dict(
        schema="dirac-closeout-v1", plan_sha256=pin, robustness_sha256=ev["robustness_sha256"],
        carry_sha256=carry_pin, window_sha256=window, full_selected=coverage,
        events=len(ledger), matched=sum(len(buckets["ALL", l, 0]) for l in w.LAGS),
        folds=w.folds(), holds=w.HOLDS, costs_bps=src["costs_bps"], proxy=src["proxy"],
        delta1="rule minus selected, same matched entries within lag",
        files={p.name: digest(p) for p in out.glob("*.csv")}, exploratory=True,
        portfolio_pnl=False, trade_recommendations=False, execution_authorized=False))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("panel", "walk", "regimes", "carry", "out"):
        p.add_argument("--"+k, type=Path, required=True)
    p.add_argument("--sha256", required=True)
    a = p.parse_args()
    with localcontext(prec=50):
        study(a.panel, a.walk, a.regimes, a.carry, a.sha256, a.out)
