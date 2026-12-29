"""10B.2. Attribute the frozen 10B.1 replay without changing any exits."""
import argparse
import csv
import json
from collections import defaultdict
from decimal import Decimal as D, localcontext
from itertools import groupby
from operator import itemgetter
from pathlib import Path

from . import fingerprints as fp, spot_study as s, spot_metrics as m
from .funding_panel import require
from .history import sha256
from .history_panel import save
from .regimes import write_csv
from .spot_paths import BASE, LOTS, UNIT, HOUR, RULES


def verify(pub, pin):
    manifest = pub/"SHA256SUMS"
    require(sha256(manifest) == pin, "wrong publication")
    hashes = {name: h for h, name in (line.split() for line in manifest.read_text().splitlines())}
    for name in ("publication.txt", "fingerprints.txt", "paired.txt", "replay/report.json",
                 "replay/designs.json", "replay/paths.csv", "replay/events.csv", "replay/comparison.csv"):
        require(sha256(pub/name) == hashes[name], "changed "+name)
    rev, = [x.split()[1] for x in (pub/"publication.txt").read_text().splitlines()
            if x.startswith("Commit ")]
    root = pub/"replay"
    doc = json.loads((root/"report.json").read_text())
    require(doc["schema"] == "dirac-spot-paths-v1" and doc["selected"] == 1025
            and doc["execution_authorized"] is False and doc["closeout_sha256"] == s.PIN,
            "wrong replay")
    specs = s.designs()
    require(json.loads((root/"designs.json").read_text()) == specs, "design drift")
    for line in (pub/"fingerprints.txt").read_text().splitlines():
        name, _, design, run = line.split()
        x = specs.pop(name)
        y = fp.identity("spot-paths", rev, fp.encode(x["spec"]))
        require(design == x["design"] == y["design"] and run == y["fingerprint"], name)
    require(not specs, "missing fingerprint")
    return rev


def entry(row, paths, hours):
    rule = row["rule"]
    require(row["side"] == "high" and int(row["entry_ms"]) == int(row["signal_ms"])
            + int(row["lag"])*HOUR, "entry timing")
    net, executions, giveback = {}, {}, []
    for x in paths:
        order = x["path"]
        require(order not in net, "duplicate path")
        fills = json.loads(x["fills"])
        require(sum(f[2] for f in fills) == LOTS and all(f[2] > 0 for f in fills), "lot mismatch")
        gross = D(sum(q*(px-BASE) for _, _, q, px, _ in fills))/(LOTS*UNIT)
        require(gross == D(x["gross"]) and all(
            D(x["net"+str(k)]) == gross-k*(2+gross/10000) for k in (1, 2, 5)), "cash mismatch")
        net[order] = D(x["net2"])
        executions[order] = fills
        giveback.append(D(x["mfe"])-gross)
    require(set(net) == set(m.orders(RULES[rule][0])), "path coverage")
    ambiguous = m.ambiguous_hours(executions)
    require(len(ambiguous) == int(row["bars"]) and int(bool(ambiguous)) == int(row["ambiguous"]),
            "ambiguity mismatch")
    for i in ambiguous:
        hours[row["series"], int(row["entry_ms"])+i*HOUR].append((rule, row["lag"]))
    keys = "low1 low2 low5 high1 high2 high5 max_mae max_draw d4_lo".split()
    a = {k: D(row[k]) for k in keys}
    require(a["low2"] == min(net.values()) and a["high2"] == max(net.values()), "net bounds")
    hit = False
    if rule == "stop":
        reasons = {v[-1][1] for v in executions.values()}
        require(reasons in ({"stop"}, {"time"}) and a["low2"] == a["high2"], "stop mismatch")
        hit = reasons == {"stop"}
        require(hit or not a["d4_lo"], "inactive stop changed return")
    return dict(**a, lag=int(row["lag"]), asset=row["series"], fold=row["fold"], z=row["z"],
                key=(row["series"], row["fold"], row["side"], row["signal_ms"]),
                net=net, giveback_low=min(giveback), giveback_high=max(giveback), hit=hit,
                ambiguous=int(bool(ambiguous)), gap_possible=int(row["gap_possible"]))


def collect(root):
    groups, hours = defaultdict(list), defaultdict(list)
    key = itemgetter(*s.KEY, "rule")
    with (root/"events.csv").open() as ef, (root/"paths.csv").open() as pf:
        blocks = groupby(csv.DictReader(pf), key)
        for row, (k, paths) in zip(csv.DictReader(ef), blocks, strict=True):
            require(key(row) == k, "event/path identity")
            a = entry(row, paths, hours)
            groups[a["lag"], row["rule"]].append(a)
    require(len(groups) == 16, "rule coverage")
    with (root/"comparison.csv").open() as f:
        refs = {(int(x["lag"]), x["rule"]): x for x in csv.DictReader(f)
                if x["series"] == "ALL" and x["fold"] == "0"}
    for lag, n in ((1, 473), (2, 552)):
        base = groups[lag, "4h"]
        require(len({x["key"] for x in base}) == len(base) == n, "entry count")
        for rule in RULES:
            rows, ref = groups[lag, rule], refs[lag, rule]
            require(len(rows) == int(ref["n"]) == n and all(
                x["key"] == b["key"] and x["low2"]-b["low2"] == x["d4_lo"]
                for x, b in zip(rows, base)), "unpaired entries")
            for metric in ("low1", "high1", "low2", "high2", "low5", "high5"):
                require(m.mean([x[metric] for x in rows]) == D(ref[metric]), "10B.1 mean drift")
    return groups, hours


def study(pub, pin, out):
    require(not out.exists(), "output exists")
    rev = verify(pub, pin)
    def fmt(v):
        return "-" if v is None else f"{v:.3f}"
    groups, hours = collect(pub/"replay")
    stats, matched, stops = [], [], []
    print("lag rule n low2 high2 medianLo tail5Lo low5 positiveQ minDropAsset minDropQ")
    for (lag, rule), rows in sorted(groups.items()):
        def add(scope, label, sample):
            for side in ("low", "high"):
                stats.append(dict(lag=lag, rule=rule, scope=scope, label=label, side=side,
                                  **m.summary(sample, side)))
            return stats[-2], stats[-1]
        lo, hi = add("all", "ALL", rows)
        cuts = []
        for field in ("asset", "fold"):
            single, omitted = [], []
            for label in sorted({x[field] for x in rows}):
                inside = [x for x in rows if x[field] == label]
                outside = [x for x in rows if x[field] != label]
                single.append(add(field, label, inside)[0]["mean"])
                if outside:
                    omitted.append(add("drop_"+field, label, outside)[0]["mean"])
            cuts.append(min(omitted) if omitted else None)
        q = f"{sum(v > 0 for v in single)}/{len(single)}"
        print(lag, rule, len(rows), *map(fmt, (lo["mean"], hi["mean"], lo["median"],
              lo["tail5"], lo["net5"])), q, *map(fmt, cuts))
        if rule == "stop":
            stops.append(dict(lag=lag, **m.stops(rows)))
    print("1h exit, lag 1 | group id n net2 net5")
    for a in stats:
        if a["lag"] == 1 and a["rule"] == "1h" and a["side"] == "low" and a["scope"] in ("asset", "fold"):
            print(a["scope"], a["label"], a["n"], fmt(a["mean"]), fmt(a["net5"]))
    print("lag2 minus lag1 on common signals | rule scope n only1 only2 low high")
    for rule in RULES:
        both = groups[1, rule]+groups[2, rule]
        for row in m.delay(both):
            matched.append(dict(rule=rule, **row))
            if row["scope"] == "matched" or row["excluded_z"]:
                print(rule, row["scope"], row["n"], row["only1"], row["only2"], fmt(row["d_lo"]), fmt(row["d_hi"]))
    print("stop vs 4h | lag hits helped hurt tied saved forgone net")
    for a in stops:
        print(a["lag"], a["hits"], a["helped"], a["hurt"], a["tied"],
              *[fmt(a[k]) for k in ("saved_per_entry", "forgone_per_entry", "delta4")])
    require(verify(pub, pin) == rev, "source changed")
    out.mkdir()
    for name, table in (("distribution", stats), ("delay", matched), ("stops", stops)):
        write_csv(out/(name+".csv"), list(table[0]), [r.values() for r in table])
    write_csv(out/"hours.csv", ["series", "open_ms", "cases", "rules", "lags"],
              [[s, t, len(v), "|".join(sorted({x for x, _ in v})), "|".join(sorted({y for _, y in v}))]
               for (s, t), v in sorted(hours.items())])
    print("Ambiguous symbol-hours", len(hours))
    save(out/"report.json", dict(schema="dirac-spot-robustness-v1", source_revision=rev,
         publication_sha256=pin, unique_hours=len(hours), exploratory=True, execution_authorized=False,
         portfolio_pnl=False, trade_recommendations=False, protection_gap_ms=None,
         files={p.name: sha256(p) for p in sorted(out.glob("*.csv"))}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publication", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with localcontext(prec=50):
        study(args.publication, args.sha256, args.out)
