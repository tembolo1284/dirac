# 10B.2 | Spot exit robustness

Run dirac_research.spot_robustness with --publication PUBLISHED10B1
--sha256 DIGEST_OF_SHA256SUMS --out NEW_DIRECTORY. Verify the receipt,
96 designs and run fingerprints before consuming the frozen replay.

All numbers are exploratory, event weighted and in bp of entry notional
unless marked as counts or percentages. No new signals or fitted parameters.
The 473 and 552 entries may overlap. They are not independent observations.

- distribution.csv covers all entries, individual assets and folds, and
  samples omitting each group. Folds 1 through 7 span 2024 Q2 to 2025 Q4.
  Low and high use per-entry path extrema at cost 2. Net1 and net5 are
  means at those costs. Costs apply per traded notional. P05 uses nearest
  rank. Tail5 averages the lowest 5% with fractional boundary weight.
  Skew uses population moments and stays blank for constant samples.
  Win_pct counts strictly positive returns. Max_mae and max_draw average
  each entry's worst path values. Giveback independently bounds MFE minus
  gross on the same path. Ambiguous and gap_possible count entries.
- delay.csv pairs symbol, quarter, direction and signal time. Same_z also
  requires the same selected threshold. Only1 and only2 count unmatched
  signals before that filter. D_lo and d_hi average the extrema of lag 2
  minus lag 1 at cost 2 over one common clock. Four-hour paths share three
  hours. One-hour paths share none. Empty comparisons stay blank.
- stops.csv compares the protective stop alone to holding four hours.
  Saved and forgone are positive magnitudes divided by all entries.
  Helped, hurt and tied count stop hits. Delta4 is saved minus forgone.
- hours.csv identifies symbol-hours where fills change under different
  high/low orders after the same history. Cases count entry-rule pairs.

Path extrema are sensitivity scenarios. Different entries can require
incompatible paths. The bounds are not probabilities or confidence intervals.
Hourly trade prices cannot establish actual fills or duration without
protection. Protection gap time stays null. No hedge or portfolio P&L is
modeled. Reserve fresh observations for confirmation.
