# Batch 09B market regimes

Run scripts/run_regimes_09b.sh --panel RUN08G --walk FIRST09A --sha256 REPORT09A_SHA --out NEW_DIR.
Requires the fully scored 09A panel. Keep all original choices and early hits.
Signal time is close availability in UTC. A pair uses the spot ratio A/B
and the premium difference A minus B in the order printed.

Each series and fold fits cuts to all training hours with 24 prior hours
inside the training period. Test windows also restart with a 24-hour warmup.
The current close is included. Future data and trade outcomes are excluded.

- Realized volatility is 10,000 times the square root of the sum of
  squared simple hourly spot returns over 24 hours.
- Directional efficiency is the absolute 24-hour spot change divided by
  the sum of absolute hourly changes. A flat path scores zero.
- Dislocation is the absolute gap from the prior 24-hour premium mean.
- High volatility and directional paths exceed the training medians.
  Extreme gaps exceed the training 90th percentile. Use nearest ranks.
- Sign uses the current premium level or spread. Weekend means Saturday
  or Sunday. UTC time blocks include the left endpoint only.

thresholds.csv stores the cuts. tagged.csv retains the original events.
regimes.csv includes baseline and six separate partitions. ALL pools
events across series within a delay. Each event appears once per axis.
Do not add axes, delays or pooled and individual series together.
Absent buckets have no observations. Positive counts quarters with
a positive mean after 1 bp per fill. BE is gross divided by turnover.

These exploratory results reuse inspected quarters. Overlap, sizing,
funding, financing, borrow and slippage preclude portfolio conclusions.
