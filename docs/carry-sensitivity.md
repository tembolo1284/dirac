# Batch 09C carry sensitivity

Use scripts/run_carry_09c.sh --panel RUN08G --walk FIRST09A --regimes FIRST09B
--sha256 REPORT09B_DIGEST --out NEW_DIR. This offline study keeps the selected
signals, delays, early hits and labels. All performance fields are in bps
of absolute entry spot notional. A pair gives each symbol equal weight.

A high signal buys spot and shorts the perpetual on the first symbol.
The second symbol reverses direction. A low signal flips both positions.
Positive funding pays shorts. Only strict interior payments count.
Missing brackets, gaps or a payment within five seconds of either endpoint
exclude the whole observation from modeled means. A verified hold without
a payment has zero funding. Unknown cash flows stay blank.

The model uses the payment mark when present. Otherwise it uses the
perpetual open of the recorded UTC funding hour as a proxy. This is
retrospective attribution. No future payment is used to select an entry.
Payments lists usable selected leg exposures. A rate is a decimal fraction.
Repeated exposures can reference the same historical payment.

Batch 06 costs apply on ACT/365. Long spot financing is 500 annual bps,
short borrow 800 valued at exit and effective capital cost 80.
There is no credit on short proceeds. Need1 includes 1 bp per fill less
gross price gains plus carry. Exact_all requires coverage without proxies
for every row. Matched_need1 and all model columns use usable rows only.
Net0, net1 and net5 use flat fees per fill. Net_1_5 charges 1 bp on entry
and 5 on exit. Stress1 doubles carrying costs at 1 bp per fill.
BE_fill is the modeled break-even fee. These are hypothetical fee cases.

Summary includes selected holds, regime slices of those holds and fixed
holds. Matched rows keep only signals usable at all five horizons.
ALL pools events within a delay. Do not add overlapping groups.
Attributed and payments CSVs cover selected holds only. No slippage,
fill likelihood, margin simulation, portfolio P&L or execution is implied.
