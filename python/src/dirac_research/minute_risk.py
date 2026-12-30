"""10B.4. Audit risk and opportunity cost on the published minute replay."""
import argparse
import csv
import json
from collections import defaultdict
from decimal import Decimal as D, localcontext
from operator import itemgetter
from pathlib import Path

from . import exit_risk as r, fingerprints as fp, spot_study as s, spot_paths as p
from .funding_panel import require
from .history import sha256
from .history_panel import save
from .minute_study import limits
from .regimes import write_csv
from .spot_metrics import mean
from .spot_minutes import load


def verify(pub, pin):
    manifest = pub/"SHA256SUMS"
    require(sha256(manifest) == pin, "wrong 10B.3 receipt")
    hashes = dict(line.split()[::-1] for line in manifest.read_text().splitlines())
    for name in ("publication.txt","tails.txt","fingerprints.txt","replay/designs.json",
                 "replay/report.json","replay/events.csv","replay/archives.json"):
        require(sha256(pub/name) == hashes[name], name)
    rev, = [x.split()[1] for x in (pub/"publication.txt").read_text().splitlines()
            if x.startswith("Commit ")]
    root = pub/"replay"
    doc = json.loads((root/"report.json").read_text())
    require(doc["schema"] == "dirac-spot-minutes-v1" and doc["execution_authorized"] is False
            and doc["exploratory"] is True and doc["selected"] == 1025
            and doc["spec"]["archives_sha256"] == sha256(root/"archives.json"), "provenance")
    designs = json.loads((root/"designs.json").read_text())
    require(len(designs) == 96, "design count")
    for line in (pub/"fingerprints.txt").read_text().splitlines():
        name, parent, design, run = line.split()
        x = designs.pop(name)
        y = fp.identity("spot-minutes", rev, fp.encode(x["spec"]))
        require(x["parent"] == parent and x["design"] == design == y["design"]
                and y["fingerprint"] == run, "fingerprint drift")
    require(not designs, "missing fingerprints")
    return rev


def collect(a):
    root = a.pub/"replay"
    with (root/"events.csv").open() as f:
        rows = list(csv.DictReader(f))
    key = itemgetter(*s.KEY)
    entries = defaultdict(dict)
    for x in rows:
        group = entries[key(x)]
        require(x["rule"] not in group, "duplicate policy")
        group[x["rule"]] = x
    require(len(entries) == 1025 and all(g.keys() == p.RULES.keys() for g in entries.values()),
            "unpaired entries")
    wanted = {(x["series"], int(x["entry_ms"])+i*p.HOUR) for x in rows for i in range(4)}
    require(len(wanted) == 2832, "window coverage")
    _, books = s.inputs(a.panel, a.closeout)
    print("Checking frozen minute archives", flush=True)
    minutes, archives = load(a.cache, books, wanted, False)
    require(archives == json.loads((root/"archives.json").read_text()), "archive drift")
    groups, traces = defaultdict(list), []
    for n, (ident, group) in enumerate(entries.items(), 1):
        meta = dict(zip(s.KEY, ident, strict=True))
        sym, t = meta["series"], int(meta["entry_ms"])
        window = [c for i in range(4) for c in minutes[sym,t+i*p.HOUR]]
        bars = p.normalize(window+[books[sym][t+4*p.HOUR]])
        event = dict(asset=sym, fold=meta["fold"])
        for rule, terms in p.RULES.items():
            x = group[rule]
            leaves, amb = r.paths(t, bars, terms)
            values = {z["fills"]: z for z in leaves}
            require(D(x["entry_open"]) == window[0].open
                    and sorted(amb) == json.loads(x["ambiguous_minutes"])
                    and json.dumps(sorted(values)) == x["fills"]
                    and all(D(x[k]) == v for k, v in limits(values).items()), f"drift {ident} {rule}")
            event[rule] = leaves
            for z in leaves:
                traces.append(dict(**meta, rule=rule, **{k: json.dumps(v, sort_keys=True)
                                   if k in ("choices","fills") else v for k, v in z.items()}))
        groups[int(meta["lag"])].append(event)
        if n % 200 == 0:
            print("Verified entries", n, flush=True)
    return groups, traces


def slices(events):
    yield "all", "ALL", events
    for name in ("asset","fold"):
        for label in sorted({e[name] for e in events}):
            yield name, label, [e for e in events if e[name] == label]
            rest = [e for e in events if e[name] != label]
            if rest:
                yield "drop_"+name, label, rest


def study(a):
    require(not a.out.exists(), "output exists")
    rev = verify(a.pub, a.pin)
    groups, traces = collect(a)
    stats, pairs, quality = [], [], []
    preview = (a.pub/"tails.txt").read_text().splitlines()[1:]
    print("lag rule n meanLo meanHi VaR95 ES95 VaR99 ES99 worst (losses use low2)")
    for lag, count in ((1,473),(2,552)):
        events = groups[lag]
        require(len(events) == count, "lag coverage")
        for rule in p.RULES:
            sample = [e[rule] for e in events]
            quality.append(dict(lag=lag, rule=rule, **r.quality(sample)))
            for scope, label, part in slices(events):
                for fee in ((1,2,5) if scope == "all" else (2,)):
                    net = "net"+str(fee)
                    for side, fn in r.SIDES:
                        d = r.risk([fn(x[net] for x in e[rule]) for e in part])
                        stats.append(dict(lag=lag, rule=rule, scope=scope, label=label,
                                          fee=fee, side=side, **d))
                    if scope == "all" and fee == 2:
                        lo, hi = stats[-2:]
                        vals = [lo["mean"], hi["mean"], -lo["es95"], -hi["es95"]]
                        line = " ".join([str(lag), rule, str(count)]+[f"{v:.4f}" for v in vals])
                        require(line in preview, "tail preview drift "+line)
                        preview.remove(line)
                        print(lag, rule, count, *(f"{v:.3f}" for v in
                              vals[:2]+[lo[k] for k in ("var95","es95","var99","es99","worst")]))
            for ref in p.RULES:
                if ref == rule or (ref not in ("1h","4h") and rule != "floor"):
                    continue
                for fee in (1,2,5):
                    ds = [r.paired(e[rule], e[ref], "net"+str(fee)) for e in events]
                    pairs.append(dict(lag=lag, rule=rule, reference=ref, fee=fee, n=count,
                        helped=sum(x["delta_lo"] > 0 for x in ds),
                        hurt=sum(x["delta_hi"] < 0 for x in ds),
                        tied=sum(x["delta_hi"] == x["delta_lo"] == 0 for x in ds),
                        **{k: mean([x[k] for x in ds]) for k in ds[0]}))
    require(not preview, "extra tail rows")
    print("floor minus reference at 2 bp | lag ref helped hurt tied deltaLo deltaHi savedLo forgoneHi")
    for x in pairs:
        if x["rule"] == "floor" and x["fee"] == 2:
            print(x["lag"], x["reference"], x["helped"], x["hurt"], x["tied"],
                  *(f"{x[k]:.3f}" for k in ("delta_lo","delta_hi","saved_lo","forgone_hi")))
    print("lag rule peakLo peakHi givebackLo givebackHi adverseGapHi partialHi")
    for x in quality:
        print(x["lag"], x["rule"], *(f"{x[k]:.3f}" for k in
              ("peak_lo","peak_hi","giveback_lo","giveback_hi")), x["adverse_gap_hi"], x["partial_hi"])
    require(verify(a.pub, a.pin) == rev, "source drift")
    a.out.mkdir()
    for name, rows in (("risk",stats),("pairs",pairs),("quality",quality),("paths",traces)):
        write_csv(a.out/(name+".csv"), list(rows[0]), [x.values() for x in rows])
    save(a.out/"report.json", dict(schema="dirac-minute-risk-v1", source_revision=rev,
         publication_sha256=a.pin, entries=1025, policy_events=8200, leaves=len(traces),
         exploratory=True, execution_authorized=False, portfolio_pnl=False,
         files={f.name: sha256(f) for f in sorted(a.out.glob("*.csv"))}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("pub","cache","panel","closeout","out"):
        parser.add_argument("--"+name, required=True, type=Path)
    parser.add_argument("--pin", required=True)
    with localcontext(prec=50):
        study(parser.parse_args())
