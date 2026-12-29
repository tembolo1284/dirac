"""Versioned synthetic long-spot entry with mandatory exit terms, in ticks, lots and UTC ms."""
from dataclasses import asdict, dataclass, fields

METHOD = "synthetic-spot-exit-v1"
SCHEMA = "dirac.spot-exit.v1"
LIMIT = 10**15
TERMS = {
    "schema": SCHEMA, "source": "synchronized_spot_bid", "owner": "dirac",
    "reference": "entry_limit", "activation": "first_fill",
    "priority": ["stop", "trail", "thesis", "time", "target"],
    "fallback": "freeze_and_reconcile", "siblings": "atomic_cap_only",
}


def require(ok, message="invalid exit policy"):
    if not ok:
        raise ValueError(message)


def units(x, low=0):
    return type(x) is int and low <= x <= LIMIT


@dataclass(frozen=True)
class ExitPolicy:
    stop_ticks: int
    target_ticks: int
    take_lots: int
    trail_ticks: int
    thesis_bid_ticks: int
    hold_ms: int
    max_age_ms: int
    max_gap_ms: int

    def spec(self):
        return {**TERMS, "priority": TERMS["priority"].copy(), **asdict(self)}


@dataclass(frozen=True)
class SpotPlan:
    lots: int
    limit_ticks: int
    created_ms: int
    exit: ExitPolicy

    def __post_init__(self):
        p = self.exit
        require(isinstance(p, ExitPolicy) and all(units(x) for x in asdict(p).values()))
        require(all(units(x, 1) for x in (self.lots, self.limit_ticks, self.created_ms,
                                          p.hold_ms, p.max_age_ms)), "invalid entry or clock")
        require(p.stop_ticks < self.limit_ticks and p.take_lots <= self.lots)
        require(not p.take_lots or p.target_ticks)
        require(not p.trail_ticks or (p.stop_ticks and p.take_lots and p.take_lots < self.lots))
        require(not p.thesis_bid_ticks or
                self.limit_ticks - p.stop_ticks < p.thesis_bid_ticks < self.limit_ticks)
        if p.stop_ticks:
            require(p.max_gap_ms > 0)
        else:
            require(not (p.max_gap_ms or p.target_ticks or p.trail_ticks or p.thesis_bid_ticks),
                    "only pure time controls can omit protection")

    def entry(self):
        return dict(side="long", lots=self.lots, limit_ticks=self.limit_ticks,
                    created_ms=self.created_ms)

    @classmethod
    def parse(cls, entry, policy):
        names = {f.name for f in fields(ExitPolicy)}
        require(isinstance(entry, dict) and set(entry) == {"side", "lots", "limit_ticks", "created_ms"}
                and entry["side"] == "long", "invalid long spot entry")
        require(isinstance(policy, dict) and set(policy) == names | TERMS.keys()
                and all(policy[k] == v for k, v in TERMS.items()), "unknown exit terms")
        return cls(entry["lots"], entry["limit_ticks"], entry["created_ms"],
                   ExitPolicy(**{k: policy[k] for k in names}))


def validate_spec(spec):
    require(spec["method"] == METHOD and len(spec["legs"]) == 1
            and spec["legs"][0].endswith(":spot"), "expected single spot exit study")
    SpotPlan.parse(spec["entry"], spec["exit"])


def experiment(plan, dataset_sha256):
    """Emit ordinary registry inputs. The plan is immutable before the first event."""
    from .fingerprints import SCHEMA as experiment_schema

    return dict(schema=experiment_schema, method=METHOD, legs=["SYN-USD:spot"],
                dataset_sha256=dataset_sha256, start="2024-01-01", split=None,
                end_exclusive="2024-01-02", lookback_hours=1, entry=plan.entry(),
                exit=plan.exit.spec(), costs_bps={"fee_per_fill": 0},
                settings={"metadata": "synthetic-v1", "risk_policy": "fixture-only-v1",
                          "execution": "observations_only", "thesis": "bid_floor",
                          "lookback_used": False})
