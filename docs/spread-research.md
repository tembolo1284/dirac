# Historical spot/perpetual spread economics

This research simulator holds equal underlying quantities of long spot
and short linear perpetuals. Prices and results remain in USDT; there
is no assumption that USDT equals USD.

The synthetic fixtures are invented examples, not market evidence.

## Signals and execution

A completed candle's premium is:

    (perpetual_close / spot_close - 1) * 10000

Entry is signalled at or above the entry threshold. Exit is signalled
at or below the exit threshold, or after the holding limit.

Signals execute at future candle opens after the configured delay.
With one latency bar, an hourly candle beginning at 00:00 becomes
available at 01:00 and can execute at 02:00.

The holding limit triggers an exit signal. Execution delay adds to
the holding period.

One position is allowed at a time. Capital capacity is not simulated.

## Economics

Both legs receive adverse slippage. Fees apply to all four executed
notionals.

Borrowing costs apply only to the financed spot fraction. The spot
cash hurdle applies only to the remainder. The collateral hurdle
applies separately.

The example cost profile is illustrative. Replace it with documented
assumptions appropriate to the venues, account, and financing source.

The perpetual sale notional is not treated as spendable cash.

## Funding

Funding uses payment-associated marks, equal underlying quantity, and
the historical signed rate. Positive funding rates pay the short.

Realized rates enter the accounting after the trade. They are not
used as advance knowledge for entry signals.

A complete estimate requires bracketing funding records and interval
continuity. Events within five seconds of entry or exit make funding
attribution uncertain.

Missing payment marks remain missing. Candle closes never substitute
for them.

Bracketing and continuity are consistency checks, not independent
proof of archive completeness.

`observed_funding` can be a partial sum. It must not be interpreted as
complete funding when `funding_status` differs from `complete`.

## Interpreting results

`net_economic_surplus` includes own-capital opportunity costs. It is
not a cash ledger balance.

It is null when funding is incomplete.

Open positions are censored instead of being liquidated at a
convenient final price. A split censors training positions and starts
a separate test segment with no position.

The aggregate covers closed trades only. It excludes censored
exposure and is not portfolio performance.

The model assumes simultaneous execution of both legs at future bar
opens. It does not model order-book depth, queue position, partial
fills, hedge delay, margin calls, liquidation, collateral transfers,
or venue failure.

Candle prices do not establish that real orders could have filled.

No proposals or orders are sent.

## Offline checks

From the repository root:

```bash
bash scripts/check_spread_research.sh
```

The check uses the existing funding fixture and makes no network
requests.

Expected:

- Fourteen new unit tests pass.
- One synthetic trade closes.
- One synthetic trade remains censored.
- Incomplete funding prevents a complete net estimate.
- Repeated runs produce identical output.

## January 2024 research

Use the existing normalized January spot and perpetual files.

Download and normalize funding if you have not already done so:

```bash
export PYTHONPATH="$PWD/python/src"

python3 -m dirac_research.funding_download \
    --symbol BTCUSDT \
    --start 2024-01 \
    --end 2024-01 \
    --output artifacts/history/btc-funding-sample

python3 -m dirac_research.funding_normalize \
    artifacts/history/btc-funding-sample/funding-manifest.json \
    --output artifacts/history/btc-funding-sample/funding.csv
```

Run the spread study:

```bash
python3 -m dirac_research.spread_research \
    --spot artifacts/history/btc-sample/spot.csv \
    --perpetual artifacts/history/btc-sample/perpetual.csv \
    --funding artifacts/history/btc-funding-sample/funding.csv \
    --costs fixtures/spread-costs.json \
    --quantity 0.01 \
    --entry-bps 10 \
    --exit-bps 2 \
    --latency-bars 1 \
    --max-hold-bars 24 \
    --interval 1h \
    --output artifacts/history/btc-sample/spreads.json
```

These thresholds are example research settings, not calibrated trade
recommendations.

The funding archive normally lacks payment marks. Complete net
estimates therefore remain unavailable until suitable marks exist.

## Importing payment marks

Save an official funding-rate API response containing:

- `symbol`
- `fundingTime`
- `fundingRate`
- `markPrice`

Then run:

```bash
python3 -m dirac_research.funding_marks \
    --funding artifacts/history/btc-funding-sample/funding.csv \
    --response artifacts/history/btc-funding-sample/funding-api.json \
    --output artifacts/history/btc-funding-sample/funding-marked.csv
```

Rerun the spread study using `funding-marked.csv`.

The importer joins exact symbol and timestamp and requires matching
funding rates. Conflicting marks fail. Both source checksums are
recorded in a sidecar.

It does not fetch or paginate API data. Missing response records
remain missing. An unavailable API is not a reason to invent marks.

## Longer samples

The existing download commands accept monthly date ranges.

Use `--split-ms` at an interior UTC candle boundary to separate
training and test segments.

Choose thresholds and cost assumptions on training data, then freeze
them before examining test results. Check sensitivity to both costs
and execution delay.

Five years of hourly observations fit within the 200,000-bar limit.
Minute data should be partitioned.

## Next development

- Executable bid/ask spread measurement.
- Contract multipliers and lot-size rounding.
- Dated-future basis and implied financing.
- Margin and collateral scenarios.
- Multi-leg reservations and temporary unhedged exposure.
- Reviewable spread proposals for Pauli.
