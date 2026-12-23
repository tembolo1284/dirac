# Bid/ask spread scenario screening

This offline screen uses the spot ask to buy and perpetual bid to sell.

It supports spot paired with a linear perpetual, priced per underlying
unit and sharing base/quote scales.

Inverse, quanto, dated, and option contracts are rejected. Contract
metadata must be verified before using real data.

All new fixtures are synthetic. The existing spread-costs.json is
illustrative.

A scenario pass is conditional research evidence. It does not
establish a live recommendation or riskless arbitrage.

## Verify

```bash
bash scripts/check_quote_screen.sh
```

Expected:

- Twelve new tests pass.
- Five synthetic quote pairs are evaluated.
- One conditional scenario passes.
- Four observations are rejected.
- Replay produces identical evidence.

Retain all rejections.

## Units

Price atoms mean quote atoms per ONE underlying base unit, not per
contract.

Displayed sizes are lots of the matching contract. Each lot represents
base_atoms_per_lot of underlying exposure.

The common increment is the least common multiple of the lot sizes.

Requested exposure rounds down and is capped by both displayed entry
sizes and both maximum lot limits. The legs therefore have equal base
exposure.

Minimum notional is tested with integer arithmetic rounded down.

The example uses:

- 100,000,000 base atoms per BTC.
- 100 quote atoms per USDT.
- 1,000 base atoms per spot lot.
- 10,000 base atoms per perpetual lot.

A request for 1,005,000 base atoms becomes 1,000,000 base atoms:
1,000 spot lots and 100 perpetual lots.

That is 0.01 BTC on each leg, with no residual exposure.

An upstream normalizer must supply exact integers. Float conversion
is not used.

## Quote validity

Each CSV row names both contracts and includes exchange timestamps,
local receipt timestamps, prices, and displayed sizes.

Observation must follow receipt, and receipt must not precede the
exchange timestamp.

The screen rejects stale quotes and excessive exchange or receipt
timestamp skew between legs.

It rejects crossed/off-tick books and incompatible units.

This requires synchronized clocks. Timestamps alone do not establish
a healthy feed.

Feed generations, sequence recovery, venue status, and trusted
receipt capture belong in the forthcoming Maxwell adapter.

CSV rows are independent snapshots. They do not constitute an
execution replay or cumulative book.

The screen does not reserve liquidity across observations.

## Economics

Entry prices use the spot ask and perpetual bid from each snapshot.

Adverse slippage is applied on top of those prices.

Both entry and exit fees, financing, and capital hurdles use the
existing spread cost engine.

Future exit prices, holding period, and funding cash are explicit
assumptions in quote-screen-rules.json.

The same assumptions apply to every observation in one run.

Assumed zero funding means a zero scenario. It is not verified funding
coverage, a prediction, or a conservative bound.

scenario_surplus_bps divides modeled surplus by modeled spot entry
notional.

It is not annualized return or return on margin.

The screen has no portfolio capital or margin model. Exit sizes and
future liquidity are unknown.

A pass means the conditional scenario exceeds the configured cost
hurdle.

It cannot establish future convergence, funding, realized fills,
margin safety, or simultaneous execution.

## Run the example

```bash
export PYTHONPATH="$PWD/python/src"

mkdir -p artifacts/quote-screen
run_dir="$(mktemp -d artifacts/quote-screen/research.XXXXXX)"

python3 -m dirac_research.quote_screen_cli \
    --contracts fixtures/quote-contracts.json \
    --rules fixtures/quote-screen-rules.json \
    --costs fixtures/spread-costs.json \
    --quotes fixtures/quote-pairs.csv \
    --output "$run_dir/screen.json"
```

This command uses synthetic data.

For real research, create verified contract/rule files, normalize
saved quotes into the same CSV schema, and replace the relevant paths.

Keep fixture files unchanged.

The CLI retains input/source hashes and refuses to overwrite existing
evidence. Code hashes do not lock the Python environment.

## Next integration

Obtain normalized spot and derivative book evidence through Maxwell
or a read-only venue adapter.

Verify:

- Contract multipliers and settlement currency.
- Product and account eligibility.
- Fee tiers and financing.
- Margin specifications.

Then model hedge delay, partial fills, collateral, and liquidation
through riskrt, and review the multi-leg proposal contract with Pauli.

The existing standalone spot approval path cannot approve this paired
spread.

This batch makes no exchange connection and issues no order,
reservation, risk approval, or Pauli proposal.
