"""One synthetic package. Rebuild from immutable fills and order observations only."""
from dataclasses import astuple, dataclass, replace

from .exit_policy import SpotPlan, require, units


@dataclass(frozen=True)
class Event:
    id: int
    now: int
    kind: str
    args: tuple[int, ...] = ()


@dataclass
class State:
    now: int = 0
    entry: str = "working"
    bought: int = 0
    sold: int = 0
    taken: int = 0
    deadline: int = 0
    generation: int = 0
    order: str = "none"
    phase: str = "none"
    reserved: int = 0
    covered: int = 0
    seq: int = 0
    observed: int = 0
    high: int = 0
    signal: str = "none"
    decision: int = 0
    desired_sale: int = 0
    gap_since: int = 0
    gap_ms: int = 0
    breached: int = 0
    freeze_and_reconcile: int = 0

    @property
    def position(self):
        return self.bought - self.sold

    def row(self):
        gap = self.position - self.covered
        closed = self.entry == "done" and self.position == 0 and self.phase == "none"
        return (*astuple(self), self.position, gap, int(closed))

    def advance(self, plan, e):
        p = plan.exit
        require(units(e.id, 1) and units(e.now, self.now) and all(map(units, e.args)), "event")
        kind, a = e.kind, e.args
        if self.gap_since:
            self.gap_ms += e.now - self.now
            if p.max_gap_ms and e.now - self.gap_since >= p.max_gap_ms:
                self.breached = 1
        self.now = e.now
        status, bid = "ok", None
        if kind == "buy":
            qty, = a
            require(self.entry != "done" and 0 < qty <= plan.lots - self.bought)
            if not self.bought:
                self.deadline = e.now + p.hold_ms
            self.bought += qty
            if self.bought == plan.lots:
                self.entry = "done"
        elif kind == "cancel_entry":
            require(not a and self.entry == "working")
            self.entry = "canceling"
        elif kind == "entry_done":
            canceled, = a
            require(self.entry == "canceling" and canceled == plan.lots - self.bought)
            self.entry = "done"
        elif kind == "bid":
            seq, when, price, synced = a
            require(seq > self.seq and 0 < when <= e.now and when >= self.observed
                    and price > 0 and synced in (0, 1))
            self.seq, self.observed = seq, when
            if not synced or e.now - when > p.max_age_ms:
                status = "stale"
            elif self.position and when >= self.deadline - p.hold_ms:
                bid = price
                self.high = max(self.high, price)
        elif kind == "clock":
            require(not a)
        else:
            self.commitment(plan, kind, a)
        if not self.position:
            self.signal, self.decision = "none", 0
        elif self.signal in ("none", "target"):
            trigger = None
            if bid is not None:
                if p.stop_ticks and bid <= plan.limit_ticks - p.stop_ticks:
                    trigger = "stop"
                elif p.trail_ticks and self.taken >= p.take_lots and bid <= self.high - p.trail_ticks:
                    trigger = "trail"
                elif p.thesis_bid_ticks and bid <= p.thesis_bid_ticks:
                    trigger = "thesis"
            if not trigger and e.now >= self.deadline:
                trigger = "time"
            if not trigger and bid is not None and p.target_ticks and bid >= plan.limit_ticks + p.target_ticks:
                if not p.take_lots or self.taken < p.take_lots:
                    trigger = "target"
            if trigger and trigger != self.signal:
                self.signal, self.decision = trigger, e.id
            if self.signal == "target" and p.take_lots and self.taken >= p.take_lots:
                self.signal, self.decision = "none", 0
        self.desired_sale = self.position if self.signal != "none" else 0
        if self.signal == "target" and p.take_lots:
            self.desired_sale = min(self.position, p.take_lots - self.taken)
        require(0 <= self.covered <= self.reserved <= self.position, "exit budget")
        if self.covered == self.position:
            self.gap_since = 0
        elif not self.gap_since:
            self.gap_since = e.now
        self.freeze_and_reconcile = int(bool(self.breached or (p.stop_ticks and self.gap_since)
                                               or self.phase in ("unknown", "canceling")))
        return status

    def commitment(self, plan, kind, args):
        p = plan.exit
        generation, *rest = args
        require(kind != "unlinked", "independent siblings require separate inventory")
        if kind in ("stop", "linked", "profit", "reduce"):
            qty, = rest
            require(self.phase == "none" and generation == self.generation + 1
                    and 0 < qty <= self.position)
            if kind in ("stop", "linked"):
                require(p.stop_ticks > 0)
            if kind in ("linked", "profit"):
                require(p.target_ticks > 0)
            if kind == "linked":
                require(self.signal in ("none", "target") and (not p.take_lots or self.taken < p.take_lots))
            if kind == "profit":
                require(self.signal == "target" and qty <= self.desired_sale)
            if kind == "reduce":
                require(self.signal not in ("none", "target"))
            self.generation, self.order, self.phase = generation, kind, "pending"
            self.reserved = qty
            return
        require(generation == self.generation and self.phase != "none")
        if kind in ("take", "stopped", "reduced"):
            qty, = rest
            require(0 < qty <= self.reserved)
            if kind == "take":
                require(self.order in ("linked", "profit") and
                        (not p.take_lots or self.taken + qty <= p.take_lots))
                self.taken += qty
            elif kind == "stopped":
                require(self.order in ("linked", "stop"))
            else:
                require(self.order == "reduce")
            self.sold += qty
            self.reserved -= qty
            # Executions never certify the state of a sibling. Wait for reconciliation.
            self.phase, self.covered = "unknown", 0
            return
        if kind in ("ack", "reconfirm"):
            coverage, = rest
            require(self.phase == ("pending" if kind == "ack" else "unknown") and self.reserved > 0)
            require(coverage <= self.reserved and (not coverage or self.order in ("stop", "linked")))
            self.phase, self.covered = "working", coverage
            return
        require(not rest)
        if kind == "cancel":
            require(self.phase == "working")
            self.phase, self.covered = "canceling", 0
        elif kind == "lost":
            self.phase, self.covered = "unknown", 0
        elif kind == "clear":
            self.order = self.phase = "none"
            self.reserved = self.covered = 0
        else:
            raise ValueError("unexpected event")


class Replay:
    def __init__(self, plan: SpotPlan):
        self.plan = plan
        self.state = State(now=plan.created_ms)
        self.journal = {}

    def apply(self, event):
        require(units(event.id, 1) and units(event.now, 1) and type(event.args) is tuple
                and all(map(units, event.args)), "invalid event fields")
        previous = self.journal.get(event.id)
        if previous is not None:
            require(previous == event, "conflicting event")
            return "duplicate"
        candidate = replace(self.state)
        status = candidate.advance(self.plan, event)
        self.state = candidate
        self.journal[event.id] = event
        return status

    def restart(self):
        recovered = Replay(self.plan)
        for event in self.journal.values():
            recovered.apply(event)
        require(recovered.state == self.state, "restart changed state")
        return recovered
