"""BTC weekly v1 power audit. Synthetic net bp only, no execution or registry writes.

Compare v1 with a proposed three-way rule using marginal 95% basic intervals.
The 20 bp reserve is sensitivity only. Both thresholds must clear to advance.
All scenarios share calendar weights and noise. Shifting a group by a constant
shifts each replicate by the same amount. IID weeks are a planning model.
"""
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from hashlib import sha256
from math import ceil, isfinite, sqrt
from pathlib import Path
from random import Random
from statistics import NormalDist

from .robustness import plan

PIN = "f23e66b586737afe49ea51e3fd32fc001ce3d2e1a67e46eb028b85e3babe36a8"
N = 1000
CASES = ((0, 0), (150, 150), (0, -150), (-100, 0), (50, 0), (100, 0), (200, 0))


def planning(sd, gap, per_group, groups, alpha):
    """One endpoint, one-sided, 80% power, known equal SD, balanced IID."""
    if (alpha not in (.05, .025) or type(groups) is not int or groups not in (1, 2)
            or type(per_group) is not int or per_group < 1
            or any(type(x) not in (int, float) or not isfinite(x) or x <= 0
                   for x in (sd, gap))):
        raise ValueError("invalid planning input")
    z = NormalDist().inv_cdf(1-alpha) + NormalDist().inv_cdf(.80)
    return z*sd*sqrt(groups/per_group), ceil(groups*(z*sd/gap)**2)


@lru_cache(maxsize=2)
def schedule(n):
    return plan(4, 9999, folds=[(0, n)])


def interval(point, draws):
    draws.sort()
    if draws[0] == draws[-1]:
        return None
    # One-based bootstrap ranks 9750, 250 and 9500 respectively.
    return (point, 2*point-draws[-250], 2*point-draws[249], 2*point-draws[-500])


def bounds(active, net):
    """One bool and integer micro-bp per scheduled week. Missing data block inference."""
    n = len(active)
    if (n not in (104, 260) or len(net) != n or any(type(a) is not bool for a in active)
            or any(type(v) is not int for v in net) or min(sum(active), n-sum(active)) < 30):
        return None
    blocks, picks = schedule(n)
    yes = [v if a else 0 for v, a in zip(net, active)]
    no = [v-y for v, y in zip(net, yes)]

    def sums(xs):
        return [sum(xs[j] for j in block) for block in blocks].__getitem__

    size, signal, other = map(sums, (active, yes, no))
    means, diffs = [], []
    for draw in picks:
        k = sum(map(size, draw))
        if k == 0 or k == n:
            return None
        mu = sum(map(signal, draw))/k/1e6
        means.append(mu)
        diffs.append(mu-sum(map(other, draw))/(n-k)/1e6)
    mu = sum(yes)/sum(active)/1e6
    delta = mu-sum(no)/(n-sum(active))/1e6
    pair = interval(mu, means), interval(delta, diffs)
    return pair if all(pair) else None


def verdict(pair, floor=0):
    if not pair or len(pair) != 2 or not isfinite(floor) or floor < 0:
        return "INCONCLUSIVE"
    if any(not x or len(x) != 4 or not all(map(isfinite, x)) or x[1] >= x[2] for x in pair):
        return "INCONCLUSIVE"
    if max(pair[0][0], pair[0][2]) < floor or max(pair[1][0], pair[1][2]) < 0:
        return "REJECTED"
    if all(min(x[0], x[1]) > h for x, h in zip(pair, (floor, 0))):
        return "PROMISING"
    return "INCONCLUSIVE"


def trial(key):
    n, i = key
    rng = Random(100000*n+i)
    active = [rng.random() < .5 for _ in range(n)]
    return bounds(active, [round(rng.gauss(0, 400)*1e6) for _ in range(n)])


def summary(rows, a, c, floor):
    old = good = bad = 0
    for row in rows:
        if row is None:
            continue
        pair = [tuple(v+d for v in x) for x, d in zip(row, (a, a-c))]
        old += all(min(x[0], x[3]) > 0 for x in pair)
        state = verdict(pair, floor)
        good += state == "PROMISING"
        bad += state == "REJECTED"
    n = len(rows)
    return old, good, bad, n-good-bad


def main():
    path = Path(__file__).resolve().parents[3]/"fixtures/coinbase-weekly-v1.json"
    if sha256(path.read_bytes()).hexdigest() != PIN:
        raise ValueError("candidate changed")
    print("BTC weekly power 1B", PIN, "execution_authorized=false")
    print("IID normal noise 400 bp, 50% signal probability,", N, "calendars per horizon")
    print("MDE at 80% power per endpoint. Counts include inconclusive trials.")
    print("v1 passes use zero floors. Proposed floor applies to active net only.")
    with ProcessPoolExecutor(max_workers=6) as pool:
        for n in (104, 260):
            for g, label in ((1, "active"), (2, "difference")):
                for alpha in (.05, .025):
                    mde, need = planning(400, 50, n//2, g, alpha)
                    print(n, label, alpha, "MDE bp", round(mde, 2), "per group for 50 bp", need, flush=True)
            rows = list(pool.map(trial, ((n, i) for i in range(N)), chunksize=10))
            print(n, "weeks, undefined", rows.count(None))
            print("active control floor v1_pass promising rejected inconclusive false_pass missed_pass")
            for a, c in CASES:
                for h in (0, 20):
                    counts = summary(rows, a, c, h)
                    positive = a > h and a > c
                    print(a, c, h, *counts, "-" if positive else counts[1],
                          N-counts[1] if positive else "-", flush=True)


if __name__ == "__main__":
    main()
