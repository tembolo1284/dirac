"""Exact fee diagnostics for unique BTC-USD buy fills in common integer units."""
import json
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256

from . import weekly_protocol as weekly
from .coinbase_archive import PLAN

COLUMNS = ["order", "fill", "gross", "commission", "role", "currency"]


def summarize(rows, target):
    """Compare commissions under the USD hypothesis. No inference of fee currency."""
    if type(target) is not int or not 0 <= target < 10000:
        raise ValueError("invalid target bp")
    orders = defaultdict(list)
    roles = Counter()
    seen = set()
    labels = hits = 0
    for order, fill, gross, fee, role, currency in rows:
        if (any(type(x) is not int or x <= 0 for x in (order, fill, gross))
                or type(fee) is not int or fee < 0 or fill in seen
                or role not in ("MAKER", "TAKER", "UNCLASSIFIED")
                or currency not in (None, "USD")):
            raise ValueError("invalid or duplicate fill")
        seen.add(fill)
        orders[order].append((gross, fee))
        roles[role] += 1
        labels += currency == "USD"
        hits += 10000 * fee == target * gross
    if not seen:
        raise ValueError("empty sample")

    def rate(group):
        return Fraction(10000 * sum(f for g, f in group), sum(g for g, f in group))

    values = sorted((len(group), rate(group)) for group in orders.values())
    total = rate([x for group in orders.values() for x in group])
    return dict(orders=len(orders), fills=len(seen), liquidity=dict(roles),
                per_order=[dict(fills=n, bp_exact=str(v)) for n, v in values],
                weighted_bp_exact=str(total), target_bp=target, fills_at_target=hits,
                orders_at_target=sum(v == target for _, v in values),
                explicit_usd_fill_labels=labels, fee_currency_verified=False)


def report():
    raw = (weekly.ROOT / "coinbase-weekly-v2.json").read_bytes()
    if sha256(raw).hexdigest() != PLAN or raw != weekly.encoded():
        raise ValueError("protocol mismatch")
    target = json.loads(raw)["template"]["costs_bps"]["fee_per_fill"]
    fixture = json.loads((weekly.ROOT / "coinbase-maker-fees-v1.json").read_bytes())
    if (fixture["schema"] != "dirac.synthetic-fees.v1" or fixture["synthetic_only"] is not True
            or fixture["columns"] != COLUMNS):
        raise ValueError("fixture mismatch")
    return dict(schema="dirac.weekly-fee-check.v1", plan_sha256=PLAN, synthetic_only=True,
                strategy_evaluated=False, execution_authorized=False,
                **summarize(fixture["rows"], target))


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, indent=2))
