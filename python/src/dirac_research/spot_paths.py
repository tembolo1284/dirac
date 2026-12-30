"""Explore ordered hourly spot trade paths using 10A decisions. No venue adapter."""
from dataclasses import replace
from decimal import Decimal as D, ROUND_HALF_EVEN
from itertools import product

from .exit_policy import ExitPolicy, SpotPlan, require
from .exit_replay import Event, State
from .walk_forward import HOUR

UNIT = 10_000
BASE = 10_000 * UNIT
LOTS = 100
# Hours, stop bp, target bp, partial lots (0 = full), trail bp, floor distance bp, target capacity/hour
RULES = {
    "1h": (1, 0, 0, 0, 0, 0, 100),
    "4h": (4, 0, 0, 0, 0, 0, 100),
    "stop": (4, 50, 0, 0, 0, 0, 100),
    "fixed": (4, 50, 100, 0, 0, 0, 100),
    "half": (4, 50, 100, 50, 0, 0, 100),
    "trail": (4, 50, 100, 50, 40, 0, 100),
    "thin": (4, 50, 100, 50, 40, 0, 25),
    "floor": (4, 50, 100, 50, 40, 30, 100),
}


def policy(args):
    hours, stop, target, take, trail, floor, cap = args
    require(all(type(x) is int and x >= 0 for x in args) and 1 <= hours <= 4
            and 1 <= cap <= LOTS, "invalid path parameters")
    p = ExitPolicy(stop*UNIT, target*UNIT, take, trail*UNIT,
                   BASE-floor*UNIT if floor else 0, hours*HOUR, 1, int(bool(stop)))
    SpotPlan(LOTS, BASE, 1, p)
    return p


def normalize(bars):
    first = bars[0].open
    def ticks(x):
        return int((x*BASE/first).to_integral_value(rounding=ROUND_HALF_EVEN))
    full = [(ticks(b.open), ticks(b.high), ticks(b.low), ticks(b.close)) for b in bars[:-1]]
    return full + [(ticks(bars[-1].open),)]


def simulate(start, bars, args, path, *, steps=1, observe=None, tape=None, discrete=False):
    """A specified order returns its full diagnostics. None explores unique fills."""
    p = policy(args)
    plan = SpotPlan(LOTS, BASE, start, p)
    require(type(steps) is int and steps in (1, 60), "invalid frequency")
    count = args[0]*steps
    require(bars and bars[0][0] == BASE, "invalid path")
    if path is None:
        require(len(bars) > count, "missing deadline")
    else:
        require(len(path) == count and set(path) <= {"H", "L"}, "invalid path")
    if tape is not None:
        require(steps == 60 and path is None, "minute exploration required")
        for i, xs in tape.items():
            require(type(i) is int and 0 <= i < count and xs
                    and all(type(v) is int and v > 0 for v in xs)
                    and (xs[0], max(xs), min(xs), xs[-1]) == bars[i], "trade path mismatch")
    else:
        require(not discrete, "missing tape")
        tape = {}
    s = State(now=start)
    step = cash = peak = draw = 0
    bottom = BASE
    fills = []
    now = start

    def send(kind, *values):
        nonlocal step
        step += 1
        require(s.advance(plan, Event(step, now, kind, values)) == "ok", "bad observation")

    send("buy", LOTS)
    if p.stop_ticks:
        send("linked" if p.target_ticks else "stop", 1, LOTS)
        send("ack", 1, LOTS)

    def barrier():
        level = max(BASE-p.stop_ticks if p.stop_ticks else 0, p.thesis_bid_ticks)
        if p.trail_ticks and s.taken >= p.take_lots:
            level = max(level, s.high-p.trail_ticks)
        return level

    def available():
        return (p.target_ticks and (not p.take_lots or s.taken < p.take_lots)
                and (not fills or fills[-1][0]//steps != index//steps))

    target = BASE+p.target_ticks

    def visit(x, opening=False):
        nonlocal bottom, cash, peak, draw
        level = barrier()
        send("bid", step+1, now, x, 1)
        bottom = min(bottom, x)
        pnl = cash + s.position*x - LOTS*BASE
        peak = max(peak, pnl)
        draw = max(draw, peak-pnl)
        why, n = s.signal, s.desired_sale
        if not n:
            return
        if why == "target":
            if not available() or x < target:
                return
            n = min(n, args[-1])
            send("take", s.generation, n)
        elif why in ("stop", "trail"):
            send("stopped", s.generation, n)
        else:
            if s.phase != "none":
                send("clear", s.generation)
            send("reduce", s.generation+1, n)
            send("reduced", s.generation, n)
        prior = bars[index-1][3] if index else BASE
        gap = opening and (prior <= target < x if why == "target" else why != "time" and x < level <= prior)
        fills.append((index, why, n, x, int(gap)))
        cash += n*x
        if s.position:
            send("reconfirm", s.generation, s.position)
            # A new trail can already be breached after the last partial.
            if x <= barrier():
                visit(x)
        else:
            send("clear", s.generation)

    def traverse(order):
        _, high, low, close = bars[index]
        a, b = (high, low) if order == "H" else (low, high)
        prices = tape[index][1:] if order is None else (a, b, close)
        for x in prices:
            if x <= barrier():
                visit(x if order is None and discrete else barrier())
            elif available() and x >= target:
                visit(target)
                if s.position and x > target:
                    visit(x)
            else:
                visit(x)
            if not s.position:
                break

    def finish():
        require(s.position == s.reserved == 0 and s.phase == "none" and s.sold == LOTS, "not flat")
        gross = D(cash-LOTS*BASE)/(LOTS*UNIT)
        turn = 2+gross/10000
        return dict(path=path, fills=tuple(fills), gross=gross, net1=gross-turn,
                    net2=gross-2*turn, net5=gross-5*turn, mfe=D(s.high-BASE)/UNIT,
                    mae=D(BASE-bottom)/UNIT, draw=D(draw)/(LOTS*UNIT),
                    gap=int(any(f[-1] for f in fills)))

    def record(order=None):
        row = finish()
        if observe is not None:
            # Draw depends on the order inside previously merged bars.
            observe(index, order, D(peak)/(LOTS*UNIT),
                    {k: v for k, v in row.items() if k not in ("draw", "path")})
        outcomes[row["fills"]] = {k: row[k] for k in ("gross", "net1", "net2", "net5")}

    outcomes, uncertain = {}, set()
    for index in range(count+1):
        now = start+index*(HOUR//steps)
        visit(bars[index][0], True)
        if not s.position:
            if path is not None:
                return finish()
            record()
            break
        require(index < count, "missed deadline")
        if index in tape:
            traverse(None)
            if not s.position:
                record()
                break
            continue
        if path is not None:
            traverse(path[index])
            if not s.position:
                return finish()
            continue

        before = s, step, cash, peak, draw, bottom, fills
        live = None
        for order in "HL":
            s, step, cash, peak, draw, bottom, fills = before
            s, fills = replace(s), fills.copy()
            traverse(order)
            if order == "H":
                first = fills
            elif fills != first:
                uncertain.add(index)
            if not s.position:
                record(order)
                continue
            # Identifiers may differ. Only merge equal economic and order states.
            if live is not None:
                require(replace(s, seq=0, decision=0) == replace(live[0], seq=0, decision=0)
                        and fills == live[-1] and cash == live[2]
                        and (observe is None or (peak, bottom) == (live[3], live[5])), "divergent live paths")
            live = s, step, cash, peak, draw, bottom, fills
        if live is None:
            break
        s, step, cash, peak, draw, bottom, fills = live
    require(outcomes and bool(uncertain) == (len(outcomes) > 1), "path coverage")
    return outcomes, uncertain


def scenarios(start, bars, args):
    return [simulate(start, bars, args, "".join(order))
            for order in product("HL", repeat=args[0])]


def bounds(paths):
    # Same history up to the hour in question. Compare only that hour's fills.
    by_prefix, ambiguous = {}, set()
    for row in paths:
        for i in range(len(row["path"])):
            key = row["path"][:i]
            fills = tuple(f for f in row["fills"] if f[0] == i)
            if by_prefix.setdefault(key, fills) != fills:
                ambiguous.add(i)
    costs = {side+str(k): fn(x["net"+str(k)] for x in paths)
             for k in (1, 2, 5) for side, fn in (("low", min), ("high", max))}
    return dict(**costs, high_first=paths[0]["net2"], low_first=paths[-1]["net2"],
                ambiguous=int(bool(ambiguous)), bars=len(ambiguous),
                gap_possible=max(x["gap"] for x in paths),
                max_mfe=max(x["mfe"] for x in paths), max_mae=max(x["mae"] for x in paths),
                max_draw=max(x["draw"] for x in paths))
