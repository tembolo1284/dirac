# Hourly premium convergence

Run `bash scripts/run_convergence.sh --demo` for two offline synthetic replays.
Run `bash scripts/run_convergence.sh` to use a single Batch 03 sample, or
pass `--batch03 DIR` for a specific directory with report.json and btc-prices,
eth-prices or sol-prices. The price input hashes must match that report.
For separate month archives, pass a repeated `--market SYMBOL DIR` plus
`--start YYYY-MM --end YYYY-MM`. Each directory must pass the hourly audit.
The script prints the new report path under artifacts/convergence.

Defaults are `--lookback 24 --z-threshold 2 --horizon 24`. Times are UTC
milliseconds when each hourly close became available. With `--split YYYY-MM-DD`,
test begins at midnight UTC, pending train episodes are censored and test
rebuilds its own lookback. Each phase must be longer than the lookback.

Premium is 10,000 times (perpetual close / spot close - 1). A-B subtracts
B's premium from A's. A new high or low breach requires absolute z at least
the threshold using the previous window's population standard deviation.
Flat windows have no signal. A sustained breach counts once. An active
episode blocks new entries through its last close.

The target is the entry window's mean. Touching or crossing it on the last
allowed hour counts as convergence. Timeouts have a full observed horizon.
An unresolved episode at a phase boundary is censored. MFE and MAE are
nonnegative best and worst directional moves from entry in bps, including
the terminal close and overshoots. No intrabar path is inferred.

Overall counts include every trigger. The full_horizon section compares
cumulative hits at each checkpoint using one denominator, all triggers with
the entire horizon available, even for early hits. Zero eligible means no
rate can be estimated. Median hit time covers eligible hits only.

Half-life percentiles summarize all rolling prior windows with 0 < AR(1)
slope < 1, in hours. Unavailable estimates are counted separately. Overlapping
windows are dependent. This descriptive report excludes fees, funding, fills
and P&L and has no execution path.
