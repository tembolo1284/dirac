# 10B.1 | Long spot path sensitivity

Run the spot_study module with --panel RUN08G --closeout FIRST09F --out NEW_DIR.
Use the normal Dirac Python environment and set PYTHONPATH to python/src.
The 09F report pins the event ledger and the 08G window, which pins six spot files.

Keep each single-symbol high-side signal and its original entry open. Include
early convergences and ignore future funding coverage. Keep delays separate.
The old hold identifies the source row. Reprice both time controls from spot.
Each entry starts with 100 synthetic lots, independent of overlapping entries.

Use 10A decisions on ordered trade prices as hypothetical bids. Simulate both
O-H-L-C and O-L-H-C independently per hour, straight between knots. Execute
touches at the level, jumps at the open, and deadlines at the next due open.
A new trail already crossed fills at the current observation. Assume immediate
protection and reconciliation. The gap flag counts opening jumps through a
barrier. Real stop coverage and elapsed intrabar time remain unknown.

Time controls hold 1h or 4h. Other rules have a four-hour deadline and a
50 bp stop. Fixed sells all at +100 bp. Half sells 50 there. Trail adds
a 40 bp drawdown from the high since entry after all 50 sell. Thin caps
that target at 25 per hour. Floor adds a -30 bp thesis proxy to trail.

Paths records exit fills as JSON arrays of zero-based hour, reason, lots,
normalized ticks and gap. Entry is 100000000 ticks. One bp is 10000 ticks.
Gross and net are bp per entry. A 1 bp fee plus 0, 1 or 4 bp slippage
applies to each traded notional. MFE and MAE are price excursions through
exit. Draw measures gross peak-to-trough equity loss with remaining lots.

Events reports per-entry extrema. Comparison averages those by series, delay
and fold. ALL weights entries equally. Fold zero pools all test quarters.
Low/high are extrema among modeled paths for each cost. High_first and
low_first use one ordering throughout at cost 2. D1 and D4 subtract the
respective time control at that cost. Ambiguous, bars and gap_possible
are counts of affected events, ambiguous event-hours and possible gap events.
An hour is ambiguous if changing its ordering after the same prefix changes
its fills. Path counts have no probability interpretation.

These seven quarters are exploratory. No hedge, carry, funding, portfolio
returns, order routing or live authority. Save design hashes only until review.
