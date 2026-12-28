"""Offline carry sensitivity on the frozen 09A signals and 09B labels."""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from decimal import Decimal as D, localcontext
from pathlib import Path

from . import regimes as r, walk_forward as w
from .attribution import attribute, load_events
from .funding_panel import require
from .history import month_bounds, sha256
from .history_panel import save
from .markouts import point
from .universe import pinned

H = w.HOUR
COSTS = dict(fee=D(1), finance=D(500), borrow=D(800), capital=D(80))
STATES = "no_payment marked proxy boundary gap".split()
KEYS = "series fold lag signal_ms".split()
FIELDS = ("status gross turnover finance borrow capital need1 exact_fund exact_net1 "
          "model_fund net0 net1 net_1_5 net5 stress1").split()


def funding(legs, feeds, books, start, end):
    statuses = {leg["status"] for leg in legs.values()}
    if "boundary_uncertain" in statuses:
        return "boundary", None, []
    if not statuses <= {"complete", "missing_marks"}:
        return "gap", None, []
    total, flows = D(0), []
    status = "no_payment"
    for s, leg in legs.items():
        events, times = feeds[s]
        direction = 1 if leg["perp"] == "short" else -1
        spot, perp = books[s]
        for e in events[bisect_right(times, start):bisect_left(times, end)]:
            t, mark = e.funding_time_ms, e.payment_mark
            if mark is None:
                status = "proxy"
                price = perp[t//H*H]
            else:
                if status == "no_payment":
                    status = "marked"
                price = mark
            amount = direction * e.funding_rate * price * 10000 / spot[start] / len(legs)
            total += amount
            flows.append([s, leg["perp"], t, e.funding_rate, mark, price, amount])
    return status, total, flows


def evaluate(row, h, books, spots, feeds):
    name, start = row["series"], int(row["entry_ms"])
    end = start+h*H
    move = point(books, name, row["side"], start, end)
    obs = dict(signal_ms=int(row["signal_ms"]), entry_ms=start, side=row["side"],
               hit_by_entry=row["early"] == "True", moves={str(h): move})
    a = attribute(name, obs, str(h), spots, feeds, COSTS)
    state, model, flows = funding(a["legs"], feeds, books, start, end)
    gross, turn = move["gross_bps"], move["turnover"]
    x = dict(status=state, gross=gross, turnover=turn, finance=a["financing_bps"],
             borrow=a["borrow_bps"], capital=a["capital_bps"], need1=a["required_funding_bps"],
             exact_fund=a["funding_bps"], exact_net1=a["net_bps"], model_fund=model)
    if model is not None:
        if x["exact_fund"] is not None:
            require(abs(model-x["exact_fund"]) < D("1e-30"), "funding disagreement")
        symbols = name.split("-")
        entry = sum(1+books[s][1][start]/spots[s][start] for s in symbols)/len(symbols)
        carry = x["finance"]+x["borrow"]+x["capital"]
        net = model-x["need1"]
        x.update(net0=net+turn, net1=net, net_1_5=net-4*(turn-entry),
                 net5=net-4*turn, stress1=net-carry)
    return x, flows


def summarize(rows):
    counts = Counter(x["status"] for x in rows)
    valid = [x for x in rows if x["model_fund"] is not None]

    def avg(key, group):
        if group:
            return sum(x[key] for x in group)/len(group)

    stats = dict(n=len(rows), **{k: counts[k] for k in STATES}, usable=len(valid))
    for k in ("gross", "finance", "borrow", "capital", "need1"):
        stats[k] = avg(k, rows)
    stats["exact_all"] = (avg("exact_net1", rows)
                          if all(x["exact_net1"] is not None for x in rows) else None)
    stats["matched_need1"] = avg("need1", valid)
    for k in ("model_fund", "net0", "net1", "net_1_5", "net5", "stress1"):
        stats[k] = avg(k, valid)
    stats["be_fill"] = avg("net0", valid)/avg("turnover", valid) if valid else None
    return stats


def inputs(panel, walk, regimes, pin):
    b = pinned(regimes/"report.json", pin)
    a = pinned(walk/"report.json", b["walk_sha256"])
    require(b["schema"] == "dirac-regimes-v1" and a["schema"] == "dirac-walk-forward-v1"
            and b["axes"] == r.AXES and b["exploratory"] is True
            and all(d[k] is False for d in (a, b) for k in (
                "funding_included", "financing_included", "portfolio_pnl",
                "execution_authorized", "trade_recommendations")), "unexpected research input")
    picked, original = r.collect(walk, a)
    tags = w.EVENTS.split()+["premium_bps"]+r.RAW+r.AXES
    rows = r.read_csv(regimes/"tagged.csv", b["files"]["tagged.csv"], " ".join(tags))
    require(len(rows) == b["events"] and len(picked) == b["selected_tests"], "wrong counts")
    seen = set()
    for row in rows:
        k = row["series"], int(row["fold"]), int(row["lag"])
        if k not in seen:
            seen.add(k)
            original[k] = {v["signal_ms"]: v for v in original[k]}
        prior = original[k].pop(row["signal_ms"], None)
        require(prior is not None, "duplicate or unknown signal")
        require(all(row[f] == v for f, v in prior.items()), "event changed")
        _, split, end = w.folds()[k[1]-1]
        r.timing(row, picked[k], month_bounds(split)[0], month_bounds(end)[0])
    require(seen == set(picked) and not any(original.values()), "missing events")
    _, books, window = w.load(panel, a["universe_sha256"])
    require(window == a["window_sha256"] == b["window_sha256"], "window mismatch")
    root = panel/"windows"/f"{w.START}_{w.END}"
    doc = pinned(root/"report.json", window)
    feeds = {}
    for s in w.SYMS:
        ref = doc["assets"][s]["funding"]
        feed, check = load_events(root/"funds"/s, s, doc, ref)
        require(feed is not None and check["inputs_sha256"] == ref["inputs_sha256"]
                and check["interval_hours"] == 8, f"unverified schedule {s}")
        feeds[s] = feed
        print(s, "rates", check["observed_events"], "missing marks", check["missing_marks"])
    return rows, books, feeds, window


def study(panel, walk, regimes, pin, out):
    require(not out.exists(), "output exists")
    rows, books, feeds, window = inputs(panel, walk, regimes, pin)
    spots = {s: book[0] for s, book in books.items()}
    groups, details, payments = defaultdict(list), [], []
    for row in rows:
        name, lag = row["series"], row["lag"]
        trials = {h: evaluate(row, h, books, spots, feeds) for h in w.HOLDS}
        matched = all(x["model_fund"] is not None for x, _ in trials.values())
        for h, (x, flows) in trials.items():
            for scope in (name, "ALL"):
                groups[scope, lag, f"{h}h"].append(x)
                if matched:
                    groups[scope, lag, f"matched_{h}h"].append(x)
            if h != int(row["hold"]):
                continue
            require(x["gross"] == D(row["gross_bps"]) and x["turnover"] == D(row["turnover"]),
                    "09A markout mismatch")
            details.append([*(row[k] for k in w.EVENTS.split()[:10]), *(x.get(k) for k in FIELDS)])
            payments.extend([*(row[k] for k in KEYS), *f] for f in flows)
            for scope in (name, "ALL"):
                groups[scope, lag, "selected"].append(x)
                for axis in r.AXES:
                    groups[scope, lag, axis+"="+row[axis]].append(x)
    require(rows and len(details) == len(rows), "unrecognized holding period")
    print("Selected events", len(details), "fixed-horizon observations", len(rows)*len(w.HOLDS))
    table = []
    show = "n no_payment marked proxy boundary gap usable matched_need1 model_fund net1 net_1_5 net5 exact_all".split()
    print("lag hold", *show)
    order = ["selected"]+[f"{p}{h}h" for p in ("", "matched_") for h in w.HOLDS]
    def sort_key(k):
        s, lag, g = k
        return s, lag, order.index(g) if g in order else len(order), g
    for key in sorted(groups, key=sort_key):
        items = groups[key]
        stats = summarize(items)
        table.append([*key, *stats.values()])
        if key[0] == "ALL" and "=" not in key[2]:
            def fmt(v):
                return "n/a" if v is None else f"{v:.3f}" if isinstance(v, D) else str(v)
            print(*key[1:], *(fmt(stats[k]) for k in show))
    out.mkdir()
    r.write_csv(out/"attributed.csv", w.EVENTS.split()[:10]+FIELDS, details)
    r.write_csv(out/"payments.csv", KEYS+
                "symbol perp time_ms rate mark model_price signed_model_bps".split(), payments)
    r.write_csv(out/"summary.csv", ["series", "lag", "group", *stats], table)
    save(out/"report.json", dict(
        schema="dirac-carry-sensitivity-v1", regimes_sha256=pin, window_sha256=window,
        events=len(details), holds=w.HOLDS, costs_bps=COSTS, entry_exit_bps=[[0,0],[1,1],[1,5],[5,5]],
        stress_carry_multiplier=2, proxy="perpetual open of recorded funding hour UTC",
        files={p.name: sha256(p) for p in out.glob("*.csv")}, exploratory=True,
        portfolio_pnl=False, trade_recommendations=False, execution_authorized=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("panel", "walk", "regimes", "out"):
        parser.add_argument("--"+flag, type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    with localcontext(prec=50):
        study(args.panel, args.walk, args.regimes, args.sha256, args.out)
