# Batch 09A walk-forward price study

Run scripts/run_walk_09a.sh --panel RUN_08G --sha256 REPORT_DIGEST --out NEW_DIR.
The run verifies the pinned 08G window, price inputs and hourly coverage.

Each fold uses 12 months for training and the next quarter for evaluation.
The seven test quarters run from 2024 Q2 through 2025 Q4. Boundaries are
UTC month starts with exclusive stops, based on close availability.
Each phase starts fresh with 24 prior hourly observations. A signal uses
the Batch 04 frozen mean and a maximum 24-hour convergence horizon.

Both delays use the same signals within each threshold. Entry is the open
one or two hours after the signal. Even the latest 24-hour exit must fall
strictly before the phase ends. Early convergence does not cancel entry.
Grid hits count convergence from signal time. Holds start at delayed entry.
Half-life is the median valid prior AR(1) estimate. Dispersion is in bps.

For each series and delay choose the highest training mean after 1 bp per
fill with at least 30 eligible signals. Break ties by shortest hold then
lowest z. Negative winners remain diagnostic. Skip if none qualify.
Keep unscored test folds visible. Never replace a choice using test results.

grid.csv contains all candidates and events.csv the selected test events.
The report weights test means by eligible count. Delta1 weights each
test minus training fee1 difference by that fold's test count.
Missing estimates stay blank or null. The fee columns deduct the stated
bps times Batch 05 turnover. Signals can overlap. No funding, financing,
borrow, slippage, portfolio accounting or execution is modeled.
