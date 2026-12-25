# Delayed hourly price markouts

Run `bash scripts/run_markouts.sh --batch03 DIR --report FILE --lag 1`.
DIR contains Batch 03 prices and report.json. FILE is a Batch 04 report for
the same assets. The runner audits the prices and reproduces Batch 04 before
writing a fresh report. The lag starts at signal availability in UTC.

For every signal, enter at the open one or more hours later and compare with
opens at the stated holding times after entry. Keep signals even if the target
was already hit. The early column counts retained signals that reached the
target by entry. Use one cohort per phase. Exclude every horizon if the last
exit is at or beyond the split or the end of the data. Empty cohorts give null.

High means long spot and short linear perpetual with equal base quantities.
Low reverses both. A-B reverses B and gives each symbol equal entry spot
notional. Results are bps of total absolute entry spot notional. Charge
1, 2, 5 or 10 illustrative bps on each leg at entry and exit. BE/fill is
sum of gross bps divided by sum of normalized turnover. A negative value
means the sample lost before costs.

These are overlapping signal observations. The study excludes funding,
borrowing, financing, margin, lot constraints and actual fill availability.
It produces no orders, portfolio returns or live trading permissions.
