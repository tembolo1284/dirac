# Funding history and premium episodes

## Integration responsibility

This batch advances Dirac's historical research track.

It does not change paper proposal generation, risk approval, or order
execution.

## Data source

Monthly Binance USD-M perpetual funding archives:

https://data.binance.vision/

Source documentation:

https://github.com/binance/binance-public-data

Funding mechanics:

https://www.binance.com/en/support/faq/detail/360033525031

The tested January 2024 BTC archive contains:

- calc_time
- funding_interval_hours
- last_funding_rate

Its rate is a signed decimal fraction per event, not a percentage or
annual rate.

The archive does not contain funding payment mark prices.

## Offline verification

From the Dirac root:

```bash
bash scripts/check_funding.sh
```

Expected synthetic result:

- Nine premium observations.
- Four episodes.
- Two closed or direction-change episodes.
- Two censored episodes.

The existing full Python test discovery also includes these tests.

## Download January funding

Use the same terminal environment as the historical candle tools:

```bash
cd ~/rust-workspace/dirac

export PYTHONPATH="$PWD/python/src"

python3 -m dirac_research.funding_download \
    --symbol BTCUSDT \
    --start 2024-01 \
    --end 2024-01 \
    --output artifacts/history/btc-funding-sample
```

No API key is required.

Checksums are verified before a manifest is published.
HTTP errors and missing archives stop the run.
Access restrictions must not be bypassed.

## Normalize

```bash
python3 -m dirac_research.funding_normalize \
    artifacts/history/btc-funding-sample/funding-manifest.json \
    --output artifacts/history/btc-funding-sample/funding.csv
```

For the tested January 2024 archive:

- Events: 93.
- Positive events: 93.
- Negative events: zero.
- Payment marks available: zero.
- Maximum interval deviation: three milliseconds.

The sum of recorded rates is a descriptive statistic, not an investment
return or cash amount.

## Timestamp handling

Original millisecond timestamps are preserved.

Some events have small timestamp deviations from the nominal interval.

The diagnostic reports:

- Number of nonexact intervals.
- Maximum absolute interval deviation.
- Intervals differing by more than 5,000 milliseconds.

The tolerance affects only that diagnostic. It does not round event
timestamps or alter the episode funding window.

No discontinuities above tolerance does not, by itself, prove complete
coverage at the beginning or end of a requested period.

Inspect the first and last event times, requested months, and provider
conventions before using the dataset in a return calculation.

## Analyze the existing January premium study

```bash
python3 -m dirac_research.episode_study \
    --premium artifacts/history/btc-sample/premium.csv \
    --funding artifacts/history/btc-funding-sample/funding.csv \
    --interval 1h \
    --output artifacts/history/btc-sample/episodes.csv
```

Outputs:

- episodes.csv
- episodes.csv.summary.json

The report records hashes of both input files.

## Episode definition

An episode starts at a watch observation.

Consecutive watch observations with the same z-score direction belong
to the same episode.

Directions describe relative deviation from the preceding rolling
window. They are not necessarily the sign of the raw premium.

An episode ends when:

- A non-watch observation arrives.
- Watch direction changes.
- A time gap occurs.
- A research/train/test phase boundary occurs.
- Input ends.

Gaps, phase boundaries, and input end produce censored episodes.
They do not imply a successful trade exit.

The reported premium change is exit premium minus entry premium.
It is not a position return.

## Funding attachment

Only observed funding events strictly inside the episode window are
attached:

```text
episode_start < funding_time < episode_end
```

Events exactly at either boundary are excluded.

This is an exploratory convention. It does not establish that a position
was actually open when funding settled.

Small timestamp differences around a boundary must not be interpreted
as evidence that an executable trade could have captured the payment.

The observed rates during an episode are retrospective outcomes.
They must not be used as entry-time forecasts.

## Funding amounts

For a linear short:

```text
gross funding amount =
    underlying quantity * payment mark * funding rate
```

Positive rates produce positive short receipts.
Negative rates produce short payments.

The helper does not model venue-specific monetary rounding.

When all selected events have supplied payment marks, the episode
output can show the gross funding coefficient for one unit of underlying.

When any required mark is missing, that field stays blank.
It also stays blank if no events are selected.

This is not total strategy P&L.

The archive normalizer leaves all payment marks unknown.
It never substitutes spot or perpetual candle closes.

## Coverage and interpretation

A zero observed funding count is not proof that no funding should have
occurred. Check dataset coverage and interval diagnostics.

A sum of rates is not a cash return because notional changes with the
payment mark and position size.

USDT is retained as the quote currency. It is not treated as USD.

Candles are not executable quotes, and an episode is not automatically
an independent trading opportunity.

## Next research milestone

Before a cost-aware strategy backtest:

- Obtain payment-associated marks or explicitly labeled approximation
  data with error analysis.
- Establish funding coverage across the complete holding period.
- Define causal entry and exit rules.
- Include fees, bid/ask spread, slippage, and execution delay.
- Include financing and collateral requirements.
- Preserve censored and unsuccessful cases.
- Evaluate untouched out-of-sample periods.

Before full basis execution, the risk and execution projects additionally
need the agreed futures and multi-leg support.

## Five-year expansion

After validating January:

```bash
python3 -m dirac_research.funding_download \
    --symbol BTCUSDT \
    --start 2021-01 \
    --end 2025-12 \
    --output artifacts/history/btc-funding-five-years

python3 -m dirac_research.funding_normalize \
    artifacts/history/btc-funding-five-years/funding-manifest.json \
    --output artifacts/history/btc-funding-five-years/funding.csv
```

Use this only with the matching five-year premium dataset.
A one-month premium study must not be presented as a five-year test.
