"""Replay the published entries at minute resolution without changing any policy."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from decimal import Decimal as D, localcontext
from itertools import groupby
from operator import itemgetter
from pathlib import Path

from . import fingerprints as fp, spot_paths as p, spot_study as s
from .funding_panel import require
from .history import sha256
from .history_panel import save
from .regimes import write_csv
from .spot_metrics import mean
from .spot_minutes import MINUTE, load
from .spot_robustness import verify

COSTS = "low1 high1 low2 high2 low5 high5".split()
FLAGS = "resolved retained introduced novel below above".split()


def sources(args):
    rev = verify(args.paths, args.prior)
    b = args.robust
    require(sha256(b/"SHA256SUMS") == args.pin, "10B.2 receipt")
    hashes = dict(line.split()[::-1] for line in (b/"SHA256SUMS").read_text().splitlines())
    for f in ("replay/report.json", "replay/hours.csv"):
        require(sha256(b/f) == hashes[f], f)
    doc = json.loads((b/"replay/report.json").read_text())
    with (b/"replay/hours.csv").open() as f:
        rows = list(csv.DictReader(f))
    flags = {(r["series"], int(r["open_ms"])): int(r["cases"]) for r in rows}
    require(len(flags) == len(rows) == doc["unique_hours"] == 299 and
            doc["source_revision"] == rev and doc["publication_sha256"] == args.prior and
            doc["schema"] == "dirac-spot-robustness-v1" and doc["execution_authorized"] is False,
            "10B.2 provenance")
    return flags


def limits(results):
    return {side+str(k): fn(x["net"+str(k)] for x in results.values())
            for side, fn in (("low", min), ("high", max)) for k in (1, 2, 5)}


def study(args):
    out = args.out
    require(not out.exists(), "output exists")
    flags = sources(args)
    _, books = s.inputs(args.panel, args.closeout)
    root = args.paths/"replay"
    with (root/"events.csv").open() as f:
        rows = list(csv.DictReader(f))
    key = itemgetter(*s.KEY, "rule")
    require(len(rows) == len(set(map(key, rows))) == 8200, "entry coverage")
    wanted = {(r["series"], int(r["entry_ms"])+i*p.HOUR) for r in rows for i in range(4)}
    require(flags.keys() <= wanted, "missing flagged windows")
    print("Requested symbol-hours", len(wanted), "including", len(flags), "flagged", flush=True)
    minutes, archive = load(args.cache, books, wanted, args.fetch)
    print("Reconciled minutes", 60*len(wanted), flush=True)
    groups, events = defaultdict(list), []
    old, new, total = Counter(), Counter(), 0
    with (root/"paths.csv").open() as f:
        blocks = groupby(csv.DictReader(f), key)
        for r, (ident, paths) in zip(rows, blocks, strict=True):
            sym, t, rule = r["series"], int(r["entry_ms"]), r["rule"]
            require(key(r) == ident and r["side"] == "high" and
                    t == int(r["signal_ms"])+int(r["lag"])*p.HOUR, "event identity")
            terms = p.RULES[rule]
            hours = [books[sym][t+i*p.HOUR] for i in range(5)]
            require(hours[0].open == D(r["entry_open"]), "entry price")
            coarse = p.normalize(hours)
            baseline, uncertain = p.simulate(t, coarse, terms, None)
            published = set()
            expected = {y["path"]: y for y in p.scenarios(t, coarse, terms)}
            for x in paths:
                y = expected.pop(x["path"])
                fills = tuple(map(tuple, json.loads(x["fills"])))
                require(fills == y["fills"] and
                        all(D(x[k]) == y[k] for k in ("gross", "net1", "net2", "net5")),
                        f"hourly path drift {ident}")
                published.add(fills)
                total += 1
            ref = limits(baseline)
            require(not expected and published == baseline.keys() and len(uncertain) == int(r["bars"])
                    and all(ref[k] == D(r[k]) for k in COSTS), "hourly bounds")
            old.update((sym, t+i*p.HOUR) for i in uncertain)
            window = [c for h in hours[:terms[0]] for c in minutes[sym, h.open_time_ms]]
            fine, amb = p.simulate(t, p.normalize(window+[hours[terms[0]]]), terms, None, steps=60)
            new.update((sym, t+i*MINUTE) for i in amb)
            bounds = limits(fine)
            rolled = {tuple((i//60, *rest) for i, *rest in fs) for fs in fine}
            if rule in ("1h", "4h"):
                require(rolled == published and bounds == ref, "time control drift")
            a, b = bool(uncertain), bool(amb)
            row = {k: r[k] for k in (*s.KEY, "entry_open", "rule")}
            row.update(resolved=int(a and not b), retained=int(a and b), introduced=int(b and not a),
                       novel=int(bool(rolled-published)), below=int(bounds["low2"] < ref["low2"]),
                       above=int(bounds["high2"] > ref["high2"]), **bounds)
            row.update({"hour_"+k: v for k, v in ref.items()})
            row.update(ambiguous_minutes=json.dumps(sorted(amb)), fills=json.dumps(sorted(fine)))
            groups[int(r["lag"]), rule].append(row)
            events.append(row)
            if len(events) % 800 == 0:
                print("Replayed entry-rule pairs", len(events), flush=True)
    require(total == 116850 and old == flags, "10B.2 hourly case counts")
    print("lag rule n resolved retained introduced novel below above low2 high2 low5 high5")
    summary = []
    for lag, count in ((1, 473), (2, 552)):
        for rule in p.RULES:
            sample = groups[lag, rule]
            require(len(sample) == count, "rule coverage")
            row = dict(lag=lag, rule=rule, n=count)
            row.update({k: sum(x[k] for x in sample) for k in FLAGS})
            row.update({k: mean([x[k] for x in sample]) for k in COSTS+["hour_"+k for k in COSTS]})
            print(lag, rule, count, *(row[k] for k in FLAGS),
                  *(f"{row[k]:.4f}" for k in COSTS[2:]))
            summary.append(row)
    remaining = {(sym, t//p.HOUR*p.HOUR) for sym, t in new}
    print("Hourly paths verified", total, "Remaining ambiguous symbol-minutes", len(new))
    print("Original hours still flagged", len(remaining & old.keys()), "Additional hours", len(remaining-old.keys()))
    out.mkdir()
    for name, table in (("events", events), ("comparison", summary)):
        write_csv(out/(name+".csv"), list(table[0]), [r.values() for r in table])
    write_csv(out/"minutes.csv", ["series", "open_ms", "cases"],
              [[sym, t, n] for (sym, t), n in sorted(new.items())])
    write_csv(out/"hours.csv", ["series", "open_ms", "old_cases", "minute_ambiguous"],
              [[sym, t, old[sym, t], int((sym, t) in remaining)] for sym, t in sorted(wanted)])
    save(out/"archives.json", archive)
    spec = dict(method="spot-minute-paths-v1", paths_sha256=args.prior, robustness_sha256=args.pin,
                archives_sha256=sha256(out/"archives.json"), rules=p.RULES, orders=["OHLC", "OLHC"],
                cap_ms=p.HOUR, costs_bps=[1, 2, 5], interval_ms=MINUTE)
    designs = {}
    for name, parent in s.designs().items():
        child = parent["spec"].copy()
        child["settings"] = dict(child.get("settings", {}), minute_replay=spec)
        design = fp.identity("spot-minutes", "", fp.encode(child))["design"]
        require(design != parent["design"], "unchanged design")
        designs[name] = dict(parent=parent["design"], spec=child, design=design)
    require(len(designs) == 96, "design coverage")
    save(out/"designs.json", designs)
    save(out/"report.json", dict(schema="dirac-spot-minutes-v1", spec=spec,
         selected=1025, hourly_paths=total, hours=len(wanted), ambiguous_minutes=len(new),
         execution_authorized=False, exploratory=True, portfolio_pnl=False, protection_gap_ms=None,
         files={f.name: sha256(f) for f in sorted(out.iterdir())}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("paths", "robust", "panel", "closeout", "cache", "out"):
        parser.add_argument("--"+name, required=True, type=Path)
    parser.add_argument("--prior", required=True)
    parser.add_argument("--pin", required=True)
    parser.add_argument("--fetch", action="store_true")
    with localcontext(prec=50):
        study(parser.parse_args())
