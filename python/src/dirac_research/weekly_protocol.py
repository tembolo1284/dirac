"""Pre-data BTC weekly protocol. Only validated, selected UTC hours belong here."""
import json
from fractions import Fraction
from pathlib import Path

from . import weekly_power as w
from .funding_panel import H
from .universe import pinned

ROOT = Path(__file__).resolve().parents[3]/"fixtures"
FIRST, WEEK = 1609718400000, 168*H
OFFSETS = (-169, -1, 1, 73)


def protocol():
    p = pinned(ROOT/"coinbase-weekly-v1.json", w.PIN)["template"]
    p["method"] = "coinbase-weekly-reversal-v2"
    s = p["settings"]
    del s["lower"], s["gate"]
    s.update(
        parent_plan_sha256=w.PIN, decision_version=2,
        calendar="UTC Monday signal times in [start,end_exclusive). Include warmup.",
        hour_offsets=list(OFFSETS), fields=["close", "close", "open", "open"],
        rounding="Exact rational net bp rounded once to micro-bp, ties to even",
        interval="Each metric uses 2*point minus ranks 9750 and 250 of 9999, one-based",
        primary_floors_bp=[0, 0], diagnostic_only_floors_bp=[20, 0],
        promising="Both estimates and their lower bounds strictly above their floors",
        rejected="Either estimate and its upper bound strictly below its floor",
        otherwise="INCONCLUSIVE. No promotion, extension or retuning",
        history="260 weeks exploratory. PROMISING permits prospective observation only",
        prospective="104 Mondays from first t with t-169h strictly after publication of a promising historical result. Evaluate once",
        execution_authorized=False)
    return {"schema": "dirac.coinbase-plan.v2", "template": p}


def calendar(phase, published_ms=None):
    if phase == "history" and published_ms is None:
        return range(FIRST, FIRST+260*WEEK, WEEK)
    if phase == "prospective" and type(published_ms) is int and published_ms >= FIRST+260*WEEK:
        start = FIRST + ((published_ms+169*H-FIRST)//WEEK+1)*WEEK
        return range(start, start+104*WEEK, WEEK)
    raise ValueError("invalid phase or publication time")


def hours(times):
    return sorted({t+i*H for t in times for i in OFFSETS})


def net(entry, sale):
    """Common integer price units. Fee 50 bp and adverse move 5 bp per fill."""
    return round(Fraction(10**10)*(Fraction(sale, entry)*9995*9950-10005*10050)/10**8)


def encoded():
    return (json.dumps(protocol(), indent=2, sort_keys=True)+"\n").encode()


def review(bars, phase, published_ms=None):
    """Ordered (start_ms, open, close) triples from a separately audited panel."""
    if (ROOT/"coinbase-weekly-v2.json").read_bytes() != encoded():
        raise ValueError("protocol mismatch")
    times = calendar(phase, published_ms)
    required = hours(times)
    out = dict(phase=phase, published_ms=published_ms, execution_authorized=False,
               primary="INCONCLUSIVE",
               sensitivity20="INCONCLUSIVE", reason="coverage")
    series = {}
    for row in bars:
        if (not isinstance(row, (list, tuple)) or len(row) != 3
                or any(type(x) is not int or x <= 0 for x in row)
                or len(series) >= len(required) or row[0] != required[len(series)]):
            return out
        series[row[0]] = row[1:]
    if len(series) != len(required):
        return out
    flags = [series[t-H][1] < series[t-169*H][1] for t in times]
    values = [net(series[t+H][0], series[t+73*H][0]) for t in times]
    pair = w.bounds(flags, values)
    out.update(active=sum(flags), control=len(flags)-sum(flags),
               primary=w.verdict(pair), sensitivity20=w.verdict(pair, 20),
               reason="evaluated" if pair else "insufficient",
               intervals_bp=[r[:3] for r in pair] if pair else None)
    return out


if __name__ == "__main__":
    print(encoded().decode(), end="")
