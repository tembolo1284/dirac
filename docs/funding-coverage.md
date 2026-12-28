# Funding coverage for the 2021 through 2025 panel

Run bash scripts/run_coverage_08f.sh --panel DIR --sha256 DIGEST --out NEW_DIR
using the original unmarked Batch 08B panel and its archived report digest.
The command replays the monthly archives and checks the normalized CSV hashes.
A successful run writes report.json last. Keep the entire output together.

The calendar reproduces the observed 08B pattern. It cannot detect an omission
common to both that reference and the input archives. For SOLUSDT in November
2022 the first four-hour label occurs on the 9th at 20 UTC. The first two-hour
label occurs on the 10th at 04 UTC, four hours after the previous observation.
The last two-hour label occurs on the 18th at 08 UTC. Eight-hour labels resume
at 16 UTC. The joint fixed-window hold remains. No slot is imputed.

Slot matching allows five seconds. Mark joins use the original millisecond.
Optionally supply --marks DIR with authorized SYMBOL.json arrays of symbol,
fundingTime (integer), fundingRate and positive markPrice (decimal strings).
Each provided record must match one event. Provenance is the caller's
responsibility. No market data API is queried.

Each SYMBOL.csv preserves event times. missing-marks.csv lists unpriced events.
Monthly gross funding in USDT for a constant short of one base unit is null
when any mark is missing or the asset month has a fixed-window hold.
The output excludes execution, portfolio returns and registry decisions.
