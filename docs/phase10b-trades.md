# 10B.5 | Trade order inside ambiguous minutes

Run dirac_research.trade_study with --pub and --pin for 10B.3, --risk and
--prior for 10B.4, --panel, --closeout, --cache (minute bars), --trades
(daily spot archive cache) and --out NEW_DIR. Only --fetch allows missing
daily trade archives to be downloaded. Keep original ZIPs and checksums.

Replay every frozen entry. Use raw trades in archive order with increasing
IDs and nondecreasing exchange times for the 159 selected symbol-minutes.
Reconcile OHLC, volume and count. Use these same minutes in every window.
Elsewhere explore the two 10B.3 candle orders. The first print is the open.
Keep the minute clock, deadlines, target terms and hourly capacity.

At 2 bp per traded notional old uses the original minute model. Order
visits all selected trades but prices intraminute crossings at the barrier.
Low2 and high2 use the crossing print for downside exits there. Opening
gaps keep their prior treatment. Novel compares fill sets, below and above
compare net bounds. Resolved, retained and introduced refer to entry-rule
ambiguity. ES95 uses low2 losses. Slip1 and slip5 reduce all non-target
sale proceeds by 1 or 5 bp before charging fees, including time exits.

These are event-level scenarios on previously examined data. Selection
uses future information. Unflagged minutes can still hide reversals.
Trade prices proxy bids. They establish neither liquidity nor execution.
No portfolio return, live action or measured time without protection.
