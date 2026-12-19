# Historical spot-perpetual research

## Purpose

Build a reproducible historical dataset and describe relative price
behavior before attempting a trading backtest.

The first study compares spot and perpetual candle closing prices.

It does not generate executable order proposals.

## Data source

Official source documentation:

https://github.com/binance/binance-public-data

Archive host:

https://data.binance.vision/

Review the provider's dataset terms before use.

These public research downloads do not require an exchange trading
account or API credentials.

If access is denied, stop and inspect the response. Do not attempt to
bypass access restrictions.

## Product identity

Initial symbols:

- BTCUSDT
- ETHUSDT
- SOLUSDT

The spot and USD-M perpetual datasets are separate markets.

USDT is the quote asset. It is not silently treated as USD.

Historical behavior on this venue is not evidence that the same
opportunity exists on Coinbase.

A perpetual has no dated maturity. Do not apply dated-futures
convergence or annualized maturity-basis formulas to these observations.

## Initial resolution

Begin with hourly candles.

Five complete calendar years produce approximately 44,000 hourly bars
per market, before considering missing data.

Minute bars can follow after validating the pipeline.

Candles contain aggregate prices, volume, and trade counts. They are
not individual trade records or order-book snapshots.

## Offline checks

```bash
bash scripts/check_history.sh
```

The tests cover:

- Month selection.
- Spot microseconds and futures milliseconds.
- Invalid numeric values.
- Checksum verification.
- Missing-slot reporting.
- Causal rolling statistics.
- Gap resets.
- Chronological split boundaries.
- Independence from future observations.

## Download one month first

From the repository root, with the Python environment activated:

```bash
export PYTHONPATH="$PWD/python/src"

python3 -m dirac_research.history_download \
    --symbol BTCUSDT \
    --interval 1h \
    --start 2024-01 \
    --end 2024-01 \
    --output artifacts/history/btc-sample
```

Downloads are sequential.

Each archive is checked against the provider's checksum.

Existing matching archives are reused. A checksum mismatch stops the
run. Missing archives and HTTP failures are not silently skipped.

The manifest records source URLs, retrieval time, archive checksums,
product identity, interval, and timestamp units.

## Normalize both markets

```bash
for market in spot perpetual; do
    python3 -m dirac_research.history_normalize \
        artifacts/history/btc-sample/manifest.json \
        --market "$market" \
        --output "artifacts/history/btc-sample/$market.csv"
done
```

The normalizer:

- Rechecks archive hashes.
- Validates timestamps and OHLC values.
- Rejects duplicates and unordered observations.
- Requires every requested month to have an archive.
- Reports missing bar slots.
- Does not forward-fill missing prices.

Review both generated `.meta.json` reports before proceeding.

## Run the first study

```bash
python3 -m dirac_research.history_study \
    --spot artifacts/history/btc-sample/spot.csv \
    --perpetual artifacts/history/btc-sample/perpetual.csv \
    --interval 1h \
    --lookback 24 \
    --output artifacts/history/btc-sample/premium.csv
```

Outputs:

- A timestamped premium research CSV.
- A `.summary.json` report.

## Five complete calendar years

After the one-month download and normalization succeed:

```bash
python3 -m dirac_research.history_download \
    --symbol BTCUSDT \
    --interval 1h \
    --start 2021-01 \
    --end 2025-12 \
    --output artifacts/history/btc-five-years

for market in spot perpetual; do
    python3 -m dirac_research.history_normalize \
        artifacts/history/btc-five-years/manifest.json \
        --market "$market" \
        --output "artifacts/history/btc-five-years/$market.csv"
done

python3 -m dirac_research.history_study \
    --spot artifacts/history/btc-five-years/spot.csv \
    --perpetual artifacts/history/btc-five-years/perpetual.csv \
    --interval 1h \
    --lookback 168 \
    --split 2025-01-01 \
    --output artifacts/history/btc-five-years/premium.csv
```

This uses 2021–2024 as the training-labeled period and 2025 as the
test-labeled period.

Choose research settings using training data only. The split does not
prevent a researcher from manually overfitting to the test results.

Rolling statistics during the test period may use preceding observations,
including earlier test observations, because those are available at the
time. They never use subsequent observations.

## Premium calculation

```text
premium_bps = (perpetual_close / spot_close - 1) * 10,000
```

This measures a closing-price discrepancy.

It is not an executable bid/ask spread.

The two closing trades may occur at different instants within their
bars, even though their bar boundaries match.

No returns or profits are calculated by this study.

## Causal research features

For each paired bar:

1. Calculate the observed closing-price premium.
2. Compare it with the preceding rolling window.
3. Record its prior-window mean, standard deviation, and z-score.
4. Add the current premium to the window afterward.

A gap in the paired observations clears the window.

The `watch` label identifies an unusual premium relative to preceding
observations. It is not a buy, sell, or risk-approved recommendation.

A completed candle is considered available at the next bar boundary.
Actual publication and processing latency are not modeled.

## Next research requirements

Before evaluating tradable performance:

- Historical funding cash flows and their timing.
- Financing and capital requirements.
- Actual fee schedules.
- Bid/ask spreads and execution assumptions.
- Margin and liquidation stress.
- Settlement and stablecoin exposure.
- Out-of-sample entry and exit rules.
- P&L attribution.
- Validation against products available through Pauli.

Dated-futures carry research additionally requires actual dated contract
histories and contract expiry and settlement metadata.

Research outputs remain separate from the standalone spot execution
bridge.
