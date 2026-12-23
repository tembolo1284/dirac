# Historical spread review

This batch evaluates a fixed spread strategy under predeclared cost
and execution-delay scenarios.

It reports every scenario and requires all scenarios to pass both
training and test evidence gates for a historical review pass.

It does not select thresholds or recommend live trades.

Choose the configuration and policy before inspecting test results.
Recording their checksums does not prove that they were chosen
beforehand. Repeatedly changing settings until the test passes
invalidates the holdout; obtain a fresh test period.

## Offline verification

```bash
bash scripts/check_spread_review.sh
```

The fixtures are synthetic.

Rejection is expected because the sample is too small and contains
censored positions.

A passing script means the review machinery works. It does not mean
the strategy passed the economic gates.

## January study

Use normalized January spot/perpetual candles and funding from the
previous batch.

Run from the repository root:

```bash
export PYTHONPATH="$PWD/python/src"

mkdir -p artifacts/spread-review
run_dir="$(mktemp -d artifacts/spread-review/january.XXXXXX)"

python3 -m dirac_research.review_sweep \
    --spot artifacts/history/btc-sample/spot.csv \
    --perpetual artifacts/history/btc-sample/perpetual.csv \
    --funding artifacts/history/btc-funding-sample/funding.csv \
    --costs fixtures/spread-costs.json \
    --plan fixtures/spread-review-plan.json \
    --policy fixtures/spread-review-policy.json \
    --output "$run_dir/review.json"

cat "$run_dir/review.md"
```

Use funding-marked.csv instead if you have validated
payment-associated marks.

Missing marks, boundary uncertainty, and incomplete schedules block
complete net estimates.

The example plan splits on January 15, 2024 UTC. For another period,
create a separate plan with an interior candle-aligned split.

The supplied rules, costs, and minimum sample size are illustrative.
Five closed trades is a software gate, not statistical sufficiency.

## Meaning of the report

- `closed_components` shows price gains and each modeled cost,
  excluding funding.
- `closed_net` is available only when all closed trades in that phase
  have complete funding accounting. It excludes censored exposure.
- `closed_net_bps` divides that economic surplus by summed spot entry
  notionals. It is neither portfolio return nor annualized yield.
- Censored fractions include all opened positions in that phase.
- Pending entries that never execute are counted separately.
- Split boundaries censor training positions and start test with no
  position. This is a research partition, not an actual liquidation.

Cost stress multiplies fee rates, slippage, financing rates, and
capital hurdle rates.

It leaves financed-spot and collateral fractions unchanged.

Delay stress reruns the entire causal execution simulation and can
change which trades occur.

## Evidence

Evidence contains all scenarios, individual records, input hashes,
and hashes of the Python package source.

Outputs refuse to overwrite existing evidence.

JSON and Markdown are separate files. If Markdown publication fails
after JSON succeeds, retain the JSON and choose a new output name
for another run.

Source hashes record code bytes, not a complete environment lockfile.

## Before recommendations

Funding completeness does not establish execution feasibility.

The candle engine assumes simultaneous fills and lacks depth, hedge
delay, margin calls, liquidation, venue credit risk, and real
portfolio capacity.

Next development:

- Executable bid/ask spread measurement.
- Contract sizing and financing verification.
- Multi-leg and margin assessment through riskrt.
- Separately reviewed proposals for Pauli.

This batch uses no Pauli or riskrt APIs and issues no order.
