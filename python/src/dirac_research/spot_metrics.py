"""Descriptive statistics for frozen spot exits. One vote per entry."""
from decimal import Decimal as D
from itertools import product
from statistics import median

from .funding_panel import require


def mean(xs):
    return sum(xs, D(0))/len(xs)


def distribution(xs):
    x = sorted(xs)
    n = len(x)
    require(n > 0, "empty sample")
    m = mean(x)
    v = sum((a-m)**2 for a in x)/n
    k, r = divmod(n, 20)
    return dict(n=n, mean=m, median=median(x), win_pct=D(100)*sum(a > 0 for a in x)/n,
                p05=x[(n-1)//20], tail5=(20*sum(x[:k])+r*x[k])/n,
                skew=sum((a-m)**3 for a in x)/n/v/v.sqrt() if v else None)


def summary(rows, side):
    stats = distribution([a[side+"2"] for a in rows])
    for field, out in ((side+"1", "net1"), (side+"5", "net5"), ("max_mae", "max_mae"),
                       ("max_draw", "max_draw"), ("giveback_"+side, "giveback")):
        stats[out] = mean([a[field] for a in rows])
    return dict(**stats, ambiguous=sum(a["ambiguous"] for a in rows),
                gap_possible=sum(a["gap_possible"] for a in rows))


def ambiguous_hours(paths):
    seen, hours = {}, set()
    for order, fills in paths.items():
        for i in range(len(order)):
            here = [f for f in fills if f[0] == i]
            if seen.setdefault(order[:i], here) != here:
                hours.add(i)
    return hours


def orders(h):
    return ["".join(t) for t in product("HL", repeat=h)]


def shifted(early, late):
    """Lag two starts one hour later. Use the same path in shared hours."""
    require(early and late, "empty paths")
    h = len(next(iter(early)))
    expected = set(orders(h))
    require(set(early) == set(late) == expected and h in (1, 4), "incomplete paths")
    d = [late[p[1:]]-early[p[:-1]] for p in orders(h+1)]
    return min(d), max(d)


def delay(rows):
    a, b = ({x["key"]: x for x in rows if x["lag"] == i} for i in (1, 2))
    require(len(a)+len(b) == len(rows), "duplicate or unknown lag")
    common = sorted(a.keys() & b.keys())
    for scope in ("matched", "same_z"):
        keys = [k for k in common if scope == "matched" or a[k]["z"] == b[k]["z"]]
        ds = [shifted(a[k]["net"], b[k]["net"]) for k in keys]
        yield dict(scope=scope, n=len(ds), only1=len(a)-len(common), only2=len(b)-len(common),
                   excluded_z=len(common)-len(ds),
                   d_lo=mean([x for x, y in ds]) if ds else None,
                   d_hi=mean([y for x, y in ds]) if ds else None)


def stops(rows):
    ds = [x["d4_lo"] for x in rows if x["hit"]]
    helped = [v for v in ds if v > 0]
    hurt = [-v for v in ds if v < 0]
    return dict(n=len(rows), hits=len(ds), helped=len(helped), hurt=len(hurt),
                tied=ds.count(0), saved_per_entry=sum(helped, D(0))/len(rows),
                forgone_per_entry=sum(hurt, D(0))/len(rows), delta4=sum(ds, D(0))/len(rows))
