"""10B.5. Refine only the frozen ambiguous symbol-minutes, in every shared window."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from decimal import Decimal as D, ROUND_HALF_EVEN, localcontext
from operator import itemgetter
from pathlib import Path

from . import fingerprints as fp, spot_paths as p, spot_study as s, spot_trades
from .exit_risk import risk
from .funding_panel import require
from .history import sha256
from .history_panel import save
from .minute_risk import verify
from .minute_study import limits
from .regimes import write_csv
from .spot_metrics import mean
from .spot_minutes import MINUTE, load

FLAGS = "resolved retained introduced novel below above".split()
MEANS = "old_lo old_hi order_lo order_hi low2 high2 low5 high5 slip1_lo slip1_hi slip5_lo slip5_hi".split()


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def stress(fills, net2, bp):
    sold = sum(q*x for _, why, q, x, _ in fills if why != "target")
    return net2-D(sold)*bp*9998/(p.LOTS*p.BASE*10000)


def compare(x, t, bars, ticks):
    terms = p.RULES[x["rule"]]
    old, prev = p.simulate(t, bars, terms, None, steps=60)
    ref = limits(old)
    require(sorted(prev) == json.loads(x["ambiguous_minutes"])
            and json.dumps(sorted(old)) == x["fills"]
            and all(D(x[k]) == v for k, v in ref.items()), "minute drift")
    tape = {i: v for i, v in ticks.items() if i < terms[0]*60}
    require(prev <= tape.keys(), "missing trades")
    ordered, out, amb, order_amb = old, old, prev, prev
    if tape:
        ordered, order_amb = p.simulate(t, bars, terms, None, steps=60, tape=tape)
        out, amb = p.simulate(t, bars, terms, None, steps=60, tape=tape, discrete=True)
    require(not amb.intersection(tape), "unresolved sampled minute")
    if x["rule"] in ("1h", "4h"):
        require(old == ordered == out, "control drift")
    a, b = limits(ordered), limits(out)
    require(order_amb == amb and all(b[k] <= a[k] for k in a), "downside repricing drift")
    row = {k: x[k] for k in (*s.KEY, "entry_open", "rule")}
    row.update(resolved=int(bool(prev) and not amb), retained=int(bool(prev) and bool(amb)),
               introduced=int(bool(amb) and not prev), novel=int(bool(out.keys()-old.keys())),
               below=int(b["low2"] < ref["low2"]), above=int(b["high2"] > ref["high2"]),
               old_lo=ref["low2"], old_hi=ref["high2"], order_lo=a["low2"], order_hi=a["high2"],
               **b)
    for bp in (1, 5):
        ys = [stress(fs, z["net2"], bp) for fs, z in out.items()]
        row[f"slip{bp}_lo"], row[f"slip{bp}_hi"] = min(ys), max(ys)
    row.update(ordered_fills=json.dumps(sorted(ordered)), fills=json.dumps(sorted(out)),
               ambiguous_minutes=json.dumps(sorted(amb)))
    return row, amb


def study(a):
    require(not a.out.exists(), "output exists")
    verify(a.pub, a.pin)
    root = a.pub/"replay"
    report = a.risk/"replay/report.json"
    for folder, pin, file in ((a.pub, a.pin, root/"minutes.csv"), (a.risk, a.prior, report)):
        m = folder/"SHA256SUMS"
        require(sha256(m) == pin and f"{sha256(file)}  replay/{file.name}" in
                m.read_text().splitlines(), "publication mismatch")
    doc = json.loads(report.read_text())
    require(doc["schema"] == "dirac-minute-risk-v1" and doc["publication_sha256"] == a.pin
            and doc["execution_authorized"] is False, "risk provenance")
    entries, flags = defaultdict(dict), Counter()
    key = itemgetter(*s.KEY)
    for x in read(root/"events.csv"):
        group = entries[key(x)]
        require(x["rule"] not in group, "duplicate")
        group[x["rule"]] = x
        flags.update((x["series"], int(x["entry_ms"])+i*MINUTE)
                     for i in json.loads(x["ambiguous_minutes"]))
    rows = read(root/"minutes.csv")
    require(len(rows) == len(flags) == 159 and flags ==
            {(x["series"], int(x["open_ms"])): int(x["cases"]) for x in rows}, "flag drift")
    require(len(entries) == 1025 and all(g.keys() == p.RULES.keys() for g in entries.values()),
            "coverage")
    starts = [(g["1h"]["series"], int(g["1h"]["entry_ms"])) for g in entries.values()]
    wanted = {(sym, t+i*p.HOUR) for sym, t in starts for i in range(4)}
    require(len(wanted) == 2832, "windows")
    _, books = s.inputs(a.panel, a.closeout)
    print("Verifying 10B.3 minute archives")
    minutes, archives = load(a.cache, books, wanted, False)
    require(archives == json.loads((root/"archives.json").read_text()), "archive drift")
    selected = {(sym, t): minutes[sym, t//p.HOUR*p.HOUR][t%p.HOUR//MINUTE] for sym, t in flags}
    tape, manifest, audit = spot_trades.collect(a.trades, selected, a.fetch)
    require(tape.keys() == flags.keys(), "trade coverage")
    total = sum(map(len, tape.values()))
    print("Reconciled", total, "trades across", len(tape), "symbol-minutes")
    events, groups, remaining = [], defaultdict(list), set()
    for (sym, t), group in zip(starts, entries.values(), strict=True):
        window = [c for i in range(4) for c in minutes[sym, t+i*p.HOUR]]
        bars = p.normalize(window+[books[sym][t+4*p.HOUR]])
        first = window[0].open
        ticks = {i: tuple(int((v*p.BASE/first).to_integral_value(rounding=ROUND_HALF_EVEN))
                          for v in tape[sym, c.open_time_ms])
                 for i, c in enumerate(window) if (sym, c.open_time_ms) in tape}
        for rule, x in group.items():
            require(D(x["entry_open"]) == first, "entry drift")
            row, amb = compare(x, t, bars, ticks)
            events.append(row)
            groups[int(x["lag"]), rule].append(row)
            remaining.update((sym, t+i*MINUTE) for i in amb)
        if len(events) % 1600 == 0:
            print("Verified entry-rule pairs", len(events))
    summary = []
    print("lag rule n resolved retained introduced novel below above orderLo orderHi low2 high2 slip1Lo slip5Lo ES95")
    for lag, n in ((1, 473), (2, 552)):
        for rule in p.RULES:
            xs = groups[lag, rule]
            require(len(xs) == n, "lag coverage")
            d = dict(lag=lag, rule=rule, n=n)
            d.update({k: sum(x[k] for x in xs) for k in FLAGS})
            d.update({k: mean([x[k] for x in xs]) for k in MEANS})
            d["es95"] = risk([x["low2"] for x in xs])["es95"]
            summary.append(d)
            print(lag, rule, n, *(d[k] for k in FLAGS), *(f"{d[k]:.4f}" for k in
                  ("order_lo","order_hi","low2","high2","slip1_lo","slip5_lo","es95")))
    require(sum(d["resolved"]+d["retained"] for d in summary) == 197, "original cases")
    print("Remaining ambiguous symbol-minutes", len(remaining))
    a.out.mkdir()
    for name, table in (("events", events), ("comparison", summary), ("trades", audit)):
        write_csv(a.out/(name+".csv"), list(table[0]), [x.values() for x in table])
    save(a.out/"archives.json", manifest)
    spec = dict(method="spot-trades-v1", minute_pin=a.pin, risk_pin=a.prior,
                flags_sha256=sha256(root/"minutes.csv"), archives_sha256=sha256(a.out/"archives.json"),
                selection="all overlapping windows", fallback="OHLC/OLHC", rules=p.RULES,
                downside=["barrier","crossing print"], target="10B.3", fees=[1,2,5],
                slip_non_target_at_fee2=[1,5])
    designs = {}
    for name, parent in json.loads((root/"designs.json").read_text()).items():
        child = parent["spec"].copy()
        child["settings"] = dict(child.get("settings", {}), trade_replay=spec)
        design = fp.identity("spot-trades", "", fp.encode(child))["design"]
        require(design != parent["design"], "unchanged design")
        designs[name] = dict(parent=parent["design"], spec=child, design=design)
    require(len({x["design"] for x in designs.values()}) == 96, "design coverage")
    save(a.out/"designs.json", designs)
    save(a.out/"report.json", dict(schema="dirac-spot-trades-v1", spec=spec, entries=len(entries),
         policy_events=len(events), minutes=len(tape), trades=total, remaining=sorted(remaining),
         exploratory=True, execution_authorized=False, portfolio_pnl=False, protection_gap_ms=None,
         files={f.name: sha256(f) for f in sorted(a.out.iterdir())}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("pub","risk","cache","trades","panel","closeout","out"):
        parser.add_argument("--"+name, required=True, type=Path)
    for name in ("pin","prior"):
        parser.add_argument("--"+name, required=True)
    parser.add_argument("--fetch", action="store_true")
    with localcontext(prec=50):
        study(parser.parse_args())
