# Delayed exits

Run scripts/run_exits.sh --batch03 DIR --batch04 FILE --funds DIR.
Supply a funding subdirectory named for each symbol. Set PYTHON_BIN
to the Dirac interpreter. Reports are offline, per event and in bps.

All variants require room for a two-hour delay and the entire holding
period within the phase. Lag1 and lag2 enter at the corresponding open
and hold to the cap. Check keeps lag2 only if the close available one
hour after the signal remains on the original side of the frozen mean.
There is no new z test. A cross at the fill cannot cancel the order.

Guard adds a 5 bp adverse move from the entry premium. Half and full
also exit on reaching the midpoint from recheck to mean or the mean.
Observe hourly closes starting one hour after entry. Stop takes priority.
Fill one hour after the trigger, no later than the cap. This is a premium
trigger, not a bound on losses. Opens assume simultaneous leg fills.

Pre deducts one bp per fill and annual finance, borrow and capital of
500, 800 and 80 bps under Batch 06 conventions. Per divides total pre by
eligible signals, assigning zero to skips. Cover counts complete trades.
Net requires all entered trades to have verified funding. Do not infer
zero payments from absent marks. Events can overlap. Nonoverlap in JSON
skips signals before the last accepted exit within each series and mode.
No portfolio aggregation, slippage model or execution.
