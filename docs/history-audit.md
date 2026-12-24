# Paired history audit

Run this offline check after normalizing Dirac's monthly spot and perpetual
candles and before interpreting a premium study. For example, if both legs
omit the first and last hours of January 2024, the study sees 742 matched
hours with zero internal gaps. The audit checks all 744 expected hours
and flags both omissions.

## Run against the January sample

Use Python 3.11 or later from the Dirac root. The input directory follows
[the existing history workflow](history-research.md). It contains
`manifest.json`, the original ZIPs under `archives/spot` and
`archives/perpetual`, and the normalized `spot.csv` and `perpetual.csv`.
The caller specifies the intended window independently of the manifest.

```bash
(
    set -euo pipefail
    cd "$HOME/rust-workspace/dirac"
    mkdir -p artifacts/history-audit
    run=$(mktemp -d artifacts/history-audit/january.XXXXXXXX)
    PYTHONPATH="$PWD/python/src" python3 -m dirac_research.history_audit \
        --root artifacts/history/btc-sample \
        --symbol BTCUSDT --interval 1h \
        --start 2024-01 --end 2024-01 --output "$run/audit.json"
)
```

For the five-year sample use `--root artifacts/history/btc-five-years`,
`--start 2021-01 --end 2025-12` and a fresh output path. Use the corresponding
symbol and directory for ETHUSDT or SOLUSDT. All prices are in USDT.
The input dates are inclusive UTC calendar months based on candle open time.
The study's train/test split still uses the time the candle became available.

## Interpret the result

| Exit | Meaning | Evidence |
| --- | --- | --- |
| 0 | Every expected opening time has both legs. | New JSON with status `complete`. |
| 3 | At least one expected pair is missing. | New JSON with status `incomplete`. Inspect the monthly counts. |
| 1 | An input, consistency check or publication failed. | No new report. Existing files are preserved. |
| 2 | Invalid CLI usage. | See `--help`. |

Each month and the total partition expected openings into `paired`,
`spot_only`, `perpetual_only` and `neither`. The longest uninterrupted
run of unpaired openings spans month boundaries. First and last unpaired
times are UTC Unix milliseconds. They are null for complete inputs.

The auditor checks market and archive identity against the downloader's
layout, verifies each local archive digest against the manifest, then
compares every decoded candle field with its normalized row. Numerically
equal decimal spellings compare equal. Raw file hashes distinguish CSV
format changes. The audit keeps a one-month coverage map and streams the
two markets. It never fills gaps or rewrites data. A missing monthly
archive or an empty archive is an input error.

The report uses `dirac-history-audit-v1` for research only. It records SHA-256
digests of the manifest and both normalized files. The manifest includes
individual ZIP digests. Keep it with the report. Trust in the original
manifest still depends on how the downloads were obtained. A complete
calendar alone says nothing about funding, quote depth or attainable P&L.
The command has no order, approval or execution path.

## Offline regression tests

```bash
bash scripts/check_history_audit.sh
bash scripts/check_history_audit.sh --five-years
```

Both checks build synthetic archives in a temporary directory, normalize
them with Dirac's existing code and compare two audit reports byte for byte.
The short run expects 744 paired hours. The longer run expects 43,824
paired hours across 60 months and exercises the change in spot timestamp
units. Both clean up their temporary data when finished.
