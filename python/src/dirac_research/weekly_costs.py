"""Synthetic one-unit round trips under the frozen weekly price convention."""
import json
from dataclasses import asdict, dataclass, replace
from fractions import Fraction
from hashlib import sha256

from . import weekly_protocol as weekly
from .coinbase_archive import PLAN

D = 10_000
MICRO = 1_000_000


@dataclass(frozen=True)
class Costs:
    """Integer bp per side. Adverse movement includes all non-fee price costs."""
    buy_fee: int
    sell_fee: int
    buy_adverse: int
    sell_adverse: int

    def __post_init__(self):
        if any(type(v) is not int or not 0 <= v < D for v in asdict(self).values()):
            raise ValueError("expected whole bp in [0, 10000)")

    def factors(self):
        buy = Fraction((D + self.buy_adverse) * (D + self.buy_fee), D**2)
        sell = Fraction((D - self.sell_adverse) * (D - self.sell_fee), D**2)
        return buy, sell

    def net_microbp(self, entry, sale):
        if any(type(v) is not int or v <= 0 for v in (entry, sale)):
            raise ValueError("expected positive integer prices in common units")
        buy, sell = self.factors()
        return round((Fraction(sale, entry) * sell - buy) * D * MICRO)

    def gross_bp(self, target=0):
        """Exact gross move giving target net bp before final rounding."""
        if type(target) is not int or target < 0:
            raise ValueError("expected a nonnegative whole bp target")
        buy, sell = self.factors()
        return (D * (buy - sell) + target) / sell


def report():
    raw = (weekly.ROOT / "coinbase-weekly-v2.json").read_bytes()
    if sha256(raw).hexdigest() != PLAN or raw != weekly.encoded():
        raise ValueError("weekly protocol mismatch")
    template = json.loads(raw)["template"]
    terms = template["costs_bps"]
    fee, move = terms["fee_per_fill"], terms["adverse_per_fill"]
    base = Costs(fee, fee, move, move)
    cases = {
        "frozen": base,
        "zero_cost": Costs(0, 0, 0, 0),
        "fees_only": Costs(fee, fee, 0, 0),
        "double_adverse": Costs(fee, fee, 2 * move, 2 * move),
        "exit_fee_plus_25": replace(base, sell_fee=fee + 25),
    }
    rows = {}
    for name, c in cases.items():
        rows[name] = dict(inputs_bp=asdict(c), flat_net_microbp=c.net_microbp(100, 100),
                          up_1pct_net_microbp=c.net_microbp(100, 101),
                          break_even_bp_exact=str(c.gross_bp()),
                          break_even_microbp=round(c.gross_bp() * MICRO))
    return dict(schema="dirac.weekly-costs.v1", plan_sha256=PLAN, cases=rows,
                primary="frozen", synthetic_only=True, strategy_evaluated=False,
                execution_authorized=False)


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, indent=2))
