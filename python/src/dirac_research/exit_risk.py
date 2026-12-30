"""Entry-level bounds for frozen exit policies on a common price history."""
from decimal import Decimal as D
from itertools import combinations, product

from .funding_panel import require
from .spot_metrics import mean
from .spot_paths import simulate

SIDES = (("lo", min), ("hi", max))


def compatible(a, b):
    return all(b.get(i, v) == v for i, v in a.items())


def paths(start, bars, terms, steps=60):
    leaves, prefix = [], {}

    def record(i, order, peak, row):
        choices = prefix.copy()
        if order is not None:
            choices[i] = order
            # A later exit requires the opposite order at this minute.
            prefix[i] = "L" if order == "H" else "H"
        g = row["gross"]
        require(peak >= max(0, g), "invalid position peak")
        row.update(choices=choices, peak=peak, giveback=peak-g,
                   capture_pct=100*max(D(0), g)/peak if peak else None,
                   partial=int(len(row["fills"]) > 1),
                   adverse_gap=int(any(f[4] and f[1] != "target" for f in row["fills"])))
        leaves.append(row)

    outcomes, amb = simulate(start, bars, terms, None, steps=steps, observe=record)
    masks = [x["choices"] for x in leaves]
    k = max(map(len, masks))
    require(sum(1 << (k-len(x)) for x in masks) == 1 << k and
            all(not compatible(a, b) for a, b in combinations(masks, 2)), "path partition")
    require({x["fills"] for x in leaves} == outcomes.keys(), "terminal coverage")
    return leaves, amb


def risk(xs):
    x = sorted(xs)
    n = len(x)
    require(n > 0, "empty sample")
    row = dict(n=n, mean=mean(x), win_pct=D(100)*sum(v > 0 for v in x)/n, worst=x[0])
    for level, den in ((95, 20), (99, 100)):
        k, r = divmod(n, den)
        row["var"+str(level)] = -x[(n-1)//den]
        row["es"+str(level)] = -(den*sum(x[:k])+r*x[k])/n
    return row


def difference(x, y):
    loss = min(x, 0)-min(y, 0)
    gain = max(x, 0)-max(y, 0)
    return dict(delta=x-y, saved=max(0, loss), added=max(0, -loss),
                extra=max(0, gain), forgone=max(0, -gain))


def paired(left, right, net):
    rows = [difference(x[net], y[net]) for x, y in product(left, right)
            if compatible(x["choices"], y["choices"])]
    require(rows, "no common history")
    return {k+"_"+side: fn(x[k] for x in rows) for k in rows[0] for side, fn in SIDES}


def quality(sample):
    row = dict(n=len(sample))
    for k in ("mfe","mae","peak","gross","giveback","capture_pct","partial","gap","adverse_gap"):
        eligible = [xs for xs in sample if all(x[k] is not None for x in xs)]
        if k == "capture_pct":
            row["capture_n"] = len(eligible)
        for side, fn in SIDES:
            v = [fn(x[k] for x in xs) for xs in eligible]
            row[k+"_"+side] = (sum(v) if k in ("partial","gap","adverse_gap")
                               else mean(v) if v else None)
    return row
