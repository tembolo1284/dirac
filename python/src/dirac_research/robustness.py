"""Conditional calendar-block diagnostics on frozen 09C test events."""
import argparse
from collections import defaultdict
from decimal import Decimal as D, localcontext
from pathlib import Path
from random import Random
from statistics import stdev

from . import carry_sensitivity as c, regimes as r, walk_forward as w
from .funding_panel import require
from .history import month_bounds, sha256
from .history_panel import save
from .universe import pinned

DAY = 24*w.HOUR
FOLDS = [(month_bounds(a)[0]//DAY, month_bounds(b)[0]//DAY) for _, a, b in w.folds()]
SERIES = w.SYMS + ["-".join(p) for p in w.PAIRS]
SCALE, SEED, DRAWS = 10**9, 90421, 9999
MIN_N, MIN_WEEKS = 30, 20
TRACKS = ("price", "model", "covered")


def load(root, pin):
    doc = pinned(root/"report.json", pin)
    files = doc["files"]
    require(doc["schema"] == "dirac-carry-sensitivity-v1" and doc["exploratory"] is True
            and doc["holds"] == list(w.HOLDS) and doc["costs_bps"] == dict(
                fee="1", finance="500", borrow="800", capital="80")
            and all(doc[k] is False for k in ("execution_authorized", "trade_recommendations",
                                              "portfolio_pnl")), "unexpected 09C study")
    require(set(files) == {"attributed.csv", "payments.csv", "summary.csv"}
            and sha256(root/"payments.csv") == files["payments.csv"], "changed payments")
    fields = w.EVENTS.split()[:10] + c.FIELDS
    rows = r.read_csv(root/"attributed.csv", files["attributed.csv"], " ".join(fields))
    header = ["series", "lag", "group", *c.summarize([])]
    table = r.read_csv(root/"summary.csv", files["summary.csv"], " ".join(header))
    require(len(rows) == doc["events"] > 0, "event count")
    groups, choices, seen = defaultdict(list), {}, set()
    for row in rows:
        s, lag, fold = row["series"], int(row["lag"]), int(row["fold"])
        key = s, lag, fold
        require(s in SERIES and lag in w.LAGS and 1 <= fold <= len(FOLDS)
                and int(row["z"]) in w.ZS and int(row["hold"]) in w.HOLDS, "bad selection")
        lo, hi = FOLDS[fold-1]
        t, _, _ = r.timing(row, choices.setdefault(key, row), lo*DAY, hi*DAY)
        require((key, t) not in seen, "duplicate signal")
        seen.add((key, t))
        st = row["status"]
        x = {k: D(row[k]) if row[k] else None for k in c.FIELDS[1:]}
        require(st in c.STATES and all(v is None or v.is_finite() for v in x.values())
                and (x["net1"] is not None) == (st in c.STATES[:3])
                and (x["exact_net1"] is not None) == (st in c.STATES[:2]), "bad coverage")
        if x["net1"] is not None:
            require(x["net1"] == x["model_fund"]-x["need1"], "net mismatch")
        if x["exact_net1"] is not None:
            require(abs(x["exact_net1"]-x["net1"]) < D("1e-30"), "exact mismatch")
        x.update(status=st, day=t//DAY, fold=fold, price=x["gross"]-x["turnover"])
        for scope in (s, "ALL"):
            groups[scope, lag].append(x)
    require(len(choices) == len(SERIES)*len(w.LAGS)*len(FOLDS), "missing selection")
    selected = [v for v in table if v["group"] == "selected"]
    require(len(selected) == len(groups) == len({(v["series"], v["lag"]) for v in selected}),
            "summary coverage")
    for v in selected:
        stats = c.summarize(groups[v["series"], int(v["lag"])])
        for k, value in stats.items():
            require(v[k] == "" if value is None else D(v[k]) == value, f"09C mismatch {k}")
    return groups, table, doc


def plan(width, draws, folds=FOLDS):
    """Use one shared set of day blocks per width, including empty days."""
    rng = Random(SEED+width)
    blocks, picks = [], [[] for _ in range(draws)]
    for lo, hi in folds:
        n = hi-lo
        full, tail = divmod(n, width)
        for size, reps in ((width, full), (tail, 1)):
            if not size or not reps:
                continue
            ids = list(range(len(blocks), len(blocks)+n))
            for i in range(n):
                blocks.append(tuple(lo+(i+j)%n for j in range(size)))
            for draw in picks:
                draw.extend(rng.choices(ids, k=reps))
    return blocks, picks


def bootstrap(days, total, n, schedule):
    blocks, picks = schedule
    require(len(picks) >= 39 and (len(picks)+1)%40 == 0, "draw count")
    sums = [sum(days[d][0] for d in b if d in days) for b in blocks]
    sizes = [sum(days[d][1] for d in b if d in days) for b in blocks]
    values, extreme = [], 0
    for draw in picks:
        m = sum(map(sizes.__getitem__, draw))
        if not m:
            return None
        z = sum(map(sums.__getitem__, draw))
        extreme += abs(z*n-total*m) >= abs(total)*m
        values.append(z/m/SCALE)
    values.sort()
    if values[0] == values[-1]:
        return None
    i = (len(values)+1)//40
    twice = 2*total/n/SCALE
    return (twice-values[-i], twice-values[i-1], stdev(values),
            (1+extreme)/(1+len(values)))


def holm(ps):
    """Leave unavailable tests blank but retain them in the family size."""
    out, largest = [None]*len(ps), 0
    for rank, i in enumerate(sorted((i for i, p in enumerate(ps) if p is not None),
                                    key=ps.__getitem__)):
        largest = max(largest, min(1, (len(ps)-rank)*ps[i]))
        out[i] = largest
    return out


def profile(events, track):
    field = dict(price="price", model="net1", covered="exact_net1")[track]
    days, weeks = {}, {}
    quarters = {f: [0, 0] for f in range(1, len(FOLDS)+1)}
    for x in events:
        if x[field] is None:
            continue
        d, f = x["day"], x["fold"]
        week = (f, (d-FOLDS[f-1][0])//7)
        amount = round(x[field]*SCALE)
        for bucket in (days.setdefault(d, [0, 0]), weeks.setdefault(week, [0, 0]), quarters[f]):
            bucket[0] += amount
            bucket[1] += 1
    total = sum(v for v, m in days.values())
    n = sum(m for v, m in days.values())
    effective = n*n/sum(m*m for v, m in weeks.values()) if n else 0
    folds = sum(m > 0 for v, m in quarters.values())
    drops = [(total-v)/(n-m)/SCALE for v, m in weeks.values() if m < n]
    stats = dict(total=len(events), n=n, days=len(days), effective_weeks=effective,
                 quarters=folds, positive=sum(v > 0 for v, m in quarters.values()),
                 mean_bps=total/n/SCALE if n else None, omit_week_min=min(drops, default=None),
                 omit_week_max=max(drops, default=None))
    supported = n >= MIN_N and effective >= MIN_WEEKS and folds == len(FOLDS)
    dates = w.folds()
    qrows = [[f, dates[f-1][1], m, v/m/SCALE if m else None,
              (total-v)/(n-m)/SCALE if m < n else None] for f, (v, m) in quarters.items()]
    return stats, qrows, (days, total, n) if supported else None


def fmt(v):
    return "n/a" if v is None or v == "" else f"{D(str(v)):.4f}"


def study(root, pin, out):
    require(not out.exists(), "output exists")
    groups, table, doc = load(root, pin)
    print("09C lag hold usable/n proxy boundary gap matched_need1 funding net0 net1 stress1 BE/fill exact_all")
    for row in table:
        g = row["group"]
        if row["series"] == "ALL" and (g == "selected" or g.startswith("matched_")):
            fields = "matched_need1 model_fund net0 net1 stress1 be_fill exact_all".split()
            print(row["lag"], g, row["usable"]+"/"+row["n"], row["proxy"], row["boundary"],
                  row["gap"], *(fmt(row[k]) for k in fields))
    rows, samples, quarters = [], [], []
    for (s, lag), events in sorted(groups.items()):
        for track in TRACKS:
            stats, q, data = profile(events, track)
            rows.append(dict(series=s, lag=lag, track=track, **stats))
            samples.append(data)
            quarters.extend([s, lag, track, *v] for v in q)
    for width in (7, 14):
        print("09D resampling", width, "days per block,", DRAWS, "draws")
        schedule = plan(width, DRAWS)
        for row, data in zip(rows, samples, strict=True):
            result = bootstrap(*data, schedule) if data else None
            low, high, se, p = result or (None,)*4
            row[f"support{width}"] = "ok" if result else "degenerate" if data else "limited"
            for k, value in (("lo", low), ("hi", high), ("se", se)):
                row[k+str(width)] = value
            if width == 7:
                row["p7"] = p if row["series"] != "ALL" and row["track"] == "model" else None
                row["holm7"] = None
    family = [x for x in rows if x["track"] == "model" and x["series"] != "ALL"]
    for row, p in zip(family, holm([x["p7"] for x in family]), strict=True):
        row["holm7"] = p
    print("09D lag track n/total posQ/Q effWeeks mean lo7 hi7 lo14 hi14 omitWeekMin omitWeekMax")
    for row in rows:
        if row["series"] == "ALL":
            keys = "effective_weeks mean_bps lo7 hi7 lo14 hi14 omit_week_min omit_week_max"
            print(row["lag"], row["track"], f'{row["n"]}/{row["total"]}',
                  f'{row["positive"]}/{row["quarters"]}', *(fmt(row[k]) for k in keys.split()))
    tested = [x for x in family if x["holm7"] is not None]
    hits = [x for x in tested if x["holm7"] <= .05]
    pos = sum(x["mean_bps"] > 0 for x in hits)
    print("Model tests", len(tested), "/", len(family), "Holm 5% positive", pos,
          "negative", len(hits)-pos)
    out.mkdir()
    r.write_csv(out/"robustness.csv", list(rows[0]), [v.values() for v in rows])
    r.write_csv(out/"quarters.csv", "series lag track fold start n mean_bps omit_bps".split(), quarters)
    save(out/"report.json", dict(
        schema="dirac-robustness-v1", carry_sha256=pin, regimes_sha256=doc["regimes_sha256"],
        events=doc["events"], costs_bps=doc["costs_bps"], folds=w.folds(), tracks=TRACKS,
        block_days=[7, 14], draws=DRAWS, seed_base=SEED, bps_scale=SCALE,
        min_n=MIN_N, min_effective_weeks=MIN_WEEKS, min_folds=len(FOLDS),
        interval="95% basic circular UTC signal-day blocks within test quarter",
        family="model net1, 7-day, two-sided centered, per series and lag, Holm",
        planned=len(family), tested=len(tested), alpha="0.05", positive=pos,
        negative=len(hits)-pos, files={p.name: sha256(p) for p in out.glob("*.csv")},
        exploratory=True, portfolio_pnl=False, execution_authorized=False,
        trade_recommendations=False))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--carry", type=Path, required=True)
    p.add_argument("--sha256", required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    with localcontext(prec=50):
        study(a.carry, a.sha256, a.out)
