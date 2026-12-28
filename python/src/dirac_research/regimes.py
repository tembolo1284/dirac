"""Offline regime attribution for the fully scored 09A walk-forward run."""
import argparse
import csv
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal as D, localcontext
from functools import cache
from hashlib import sha256 as digest
from pathlib import Path

from . import walk_forward as w
from .funding_panel import require
from .history import month_bounds, read_candles, sha256
from .history_panel import save
from .markouts import point
from .universe import pinned

H = w.HOUR
AXES = "volatility trend dislocation sign day utc".split()
RAW = "rv_bps efficiency gap_bps".split()


def features(spot, x, i):
    require(24 <= i < len(x) == len(spot), "incomplete lookback")
    p = spot[i-24:i+1]
    steps = [b-a for a, b in zip(p, p[1:])]
    rv = sum((v/a)**2 for v, a in zip(steps, p)).sqrt() * 10000
    path = sum(map(abs, steps))
    efficiency = abs(p[-1]-p[0])/path if path else D(0)
    gap = abs(x[i] - sum(x[i-24:i])/24)
    return rv, efficiency, gap


def fit(at, start, stop):
    require(stop > start+24, "short training window")
    columns = zip(*(at(i) for i in range(start+24, stop)))
    return tuple(sorted(c)[(len(c)*q-1)//100] for c, q in zip(columns, (50, 50, 90)))


def classify(raw, cuts, premium, t):
    dt = datetime.fromtimestamp(t//1000, timezone.utc)
    return (
        "high" if raw[0] > cuts[0] else "low",
        "directional" if raw[1] > cuts[1] else "choppy",
        "extreme" if raw[2] > cuts[2] else "ordinary",
        "positive" if premium > 0 else "negative" if premium < 0 else "zero",
        "weekend" if dt.weekday() >= 5 else "weekday",
        ("00-06", "06-12", "12-18", "18-24")[dt.hour//6],
    )


def read_csv(path, pin, header):
    data = path.read_bytes()
    require(digest(data).hexdigest() == pin, f"changed {path.name}")
    reader = csv.DictReader(data.decode().splitlines())
    require(reader.fieldnames == header.split(), f"unexpected {path.name} header")
    return list(reader)


def write_csv(path, header, rows):
    with path.open("x", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def collect(root, doc):
    def key(r):
        return r["series"], int(r["fold"]), int(r["lag"])

    def read(name, fields):
        return read_csv(root/name, doc["files"][name], fields)

    picked = {}
    for r in read("grid.csv", w.FIELDS):
        if r["phase"] == "test" and r["selected"] == "True":
            require(key(r) not in picked, "duplicate choice")
            picked[key(r)] = r
    by_key, seen = defaultdict(list), set()
    for r in read("events.csv", w.EVENTS):
        k = key(r)
        token = k, int(r["signal_ms"])
        require(k in picked and token not in seen, "unknown or repeated event")
        seen.add(token)
        by_key[k].append(r)
    require(set(picked) == set(by_key), "unscored selection")
    return picked, by_key


def timing(r, choice, lo, stop):
    t, entry, end = (int(r[k+"_ms"]) for k in ("signal", "entry", "exit"))
    require(all(r[k] == choice[k] for k in ("z", "hold", "lag"))
            and r["side"] in ("high", "low") and t % H == 0
            and lo+24*H <= t and t+26*H < stop
            and entry == t+int(r["lag"])*H and end == entry+int(r["hold"])*H < stop,
            "invalid choice, time or fold")
    return t, entry, end


def means(items):
    n = len(items)
    gross = sum(g for _, g, v in items)
    volume = sum(v for _, g, v in items)
    return (n, gross/n, (gross-volume)/n, (gross-5*volume)/n, gross/volume)


def reconcile(items, expected, field):
    n, *values = means(items)
    require(n == int(expected["n"]) and all(
        abs(x-D(expected[k])) < D("1e-30")
        for k, x in zip(("gross", "fee1", "fee5"), values)), f"09A mismatch {field}")


def summarize(items):
    pnl = defaultdict(D)
    for fold, g, v in items:
        pnl[fold] += g-v
    n, *values = means(items)
    return n, len(pnl), sum(x > 0 for x in pnl.values()), *values


def study(panel, root, pin, out):
    doc = pinned(root/"report.json", pin)
    require(doc["schema"] == "dirac-walk-forward-v1"
            and doc["folds"] == [list(f) for f in w.folds()]
            and all(doc[k] is False for k in ("funding_included", "financing_included",
                                               "portfolio_pnl", "execution_authorized",
                                               "trade_recommendations")), "wrong study")
    picked, events = collect(root, doc)
    prices, books, window = w.load(panel, doc["universe_sha256"])
    require(window == doc["window_sha256"], "wrong 08G window")
    base = panel/"windows"/f"{w.START}_{w.END}"
    audit = pinned(base/"report.json", window)
    closes = {}
    for s in w.SYMS:
        p = base/(s[:-4].lower()+"-prices")/"spot.csv"
        closes[s] = [bar.close for bar in read_candles(p, "spot", "1h")]
        require(sha256(p) == audit["assets"][s]["inputs_sha256"]["spot.csv"], "spot changed")

    groups, cuts, tagged = defaultdict(list), [], []
    for name, x in prices.items():
        legs = name.split("-")
        spot = closes[legs[0]]
        if len(legs) == 2:
            spot = [a/b for a, b in zip(spot, closes[legs[1]], strict=True)]

        @cache
        def at(i):
            return features(spot, x, i)

        for fold, dates in enumerate(w.folds(), 1):
            start, split, end = [month_bounds(m)[0] for m in dates]
            a, b = max(0, (start-w.FIRST)//H), (split-w.FIRST)//H
            cut = fit(at, a, b)
            cuts.append([name, fold, *dates, b-a-24, *cut])
            for lag in w.LAGS:
                k = name, fold, lag
                choice = picked.pop(k)
                items = []
                for r in events[k]:
                    t, entry, exit_ms = timing(r, choice, split, end)
                    i = (t-w.FIRST)//H
                    raw = at(i)
                    labels = classify(raw, cut, x[i], t)
                    val = point(books, name, r["side"], entry, exit_ms)
                    g, v = D(r["gross_bps"]), D(r["turnover"])
                    require((g, v) == (val["gross_bps"], val["turnover"]), "markout changed")
                    tagged.append([*(r[f] for f in w.EVENTS.split()), x[i], *raw, *labels])
                    item = fold, g, v
                    items.append(item)
                    for scope in (name, "ALL"):
                        groups[scope, lag, "baseline", "all"].append(item)
                        for axis, label in zip(AXES, labels, strict=True):
                            groups[scope, lag, axis, label].append(item)
                reconcile(items, choice, k)
        at.cache_clear()
        for lag in w.LAGS:
            reconcile(groups[name, lag, "baseline", "all"], doc["out_of_sample"][name][str(lag)], name)
    require(not picked, "extra series or folds")
    print("Reconciled", len(tagged), "events in", len(events), "selected quarterly tests")
    table = []
    print("lag axis state n folds positive gross fee1 fee5 BE/fill")
    for k, items in sorted(groups.items()):
        n, folds, positive, *v = summarize(items)
        table.append([*k, n, folds, positive, *v])
        if k[0] == "ALL":
            print(*k[1:], n, folds, positive, *(f"{z:.3f}" for z in v))

    out.mkdir()
    write_csv(out/"tagged.csv", w.EVENTS.split()+["premium_bps"]+RAW+AXES, tagged)
    write_csv(out/"thresholds.csv",
              "series fold start split stop hours rv50 efficiency50 gap90".split(), cuts)
    write_csv(out/"regimes.csv",
              "series lag axis state n folds positive gross fee1 fee5 be_fill".split(), table)
    save(out/"report.json", dict(
        schema="dirac-regimes-v1", walk_sha256=pin, window_sha256=window,
        events=len(tagged), selected_tests=len(events), axes=AXES,
        files={p.name: sha256(p) for p in out.glob("*.csv")},
        exploratory=True, funding_included=False, financing_included=False,
        portfolio_pnl=False, execution_authorized=False, trade_recommendations=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("panel", "walk", "out"):
        parser.add_argument("--"+flag, type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    with localcontext(prec=50):
        study(args.panel, args.walk, args.sha256, args.out)
