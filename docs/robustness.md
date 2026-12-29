# Batch 09D robustness

Run scripts/run_robustness_09d.sh --carry FIRST09C --sha256 REPORT_DIGEST --out NEW_DIR.
Keep the 09A selections frozen. Reconcile selected observations to 09C.
Every mean is event weighted in bps per unit of absolute entry spot notional.
ALL pools series within one lag. Do not combine lags or sum overlapping trades.

Price uses every gross observation less 1 bp times turnover. Model uses
net1 with 09C costs on usable observations including proxies. Covered uses
exact_net1 only where marks are complete or no payment occurs. This subset
can favor short holds. Missing events stay excluded. Only exact_all in
the 09C table requires complete funding coverage for the entire row.

Each draw resamples circular blocks of UTC signal days within each test
quarter. Empty days remain. All series and lags share each draw. Truncate
the last block to preserve quarter length. Add event sums and counts before
dividing. Round each event to 1e-9 bps. Use seed 90421 plus block days.
Block joins can break dependence. The bootstrap assumes approximate
stationarity within each quarter and conditions on the original selections.

Robustness reports pointwise 95% basic intervals and bootstrap standard
errors using 9999 draws. Seven days is primary. Fourteen is a sensitivity.
Effective weeks equal n squared divided by the sum of squared counts in
seven-day bins starting each quarter. This measures concentration only.
Require 30 events, 20 effective weeks and all seven test quarters for
intervals. These are diagnostic thresholds. Suppress inference for any
empty draw or a constant bootstrap distribution. Keep point estimates.

Test zero mean only for the 42 model series and lag combinations at seven
days. Count absolute centered bootstrap means at least as large as the
absolute observed mean. Add one to numerator and denominator. Holm adjusts
across all 42, including unavailable tests in the family size. Pooled
results are descriptive. The correction does not cover past exploration.
Omit-week bounds show the extremes after deleting one occupied week.
Quarters reports means and the mean after omitting each quarter.

These reused quarters allow exploratory diagnostics only. No refitting,
portfolio P&L, trade recommendation, execution or registry changes.
