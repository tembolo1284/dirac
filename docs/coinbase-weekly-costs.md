# Coinbase weekly v2 cost sensitivity

Run python -m dirac_research.weekly_costs with python/src on PYTHONPATH.
The only primary case uses the frozen fees and adverse moves. Zero costs and
fees alone isolate components. Doubling adverse moves and adding 25 bp to
the exit fee are separate hypothetical stresses. No case estimates a fee tier.

For each unit of BTC, apply adverse price movement first, then charge the fee
on that side's adjusted value. Express net bp relative to the entry open.
If g is the gross move in bp, frozen net bp before rounding is
0.9945025 * g - 110. Round once to micro-bp, ties to even.
Break-even is a continuous price threshold, independent of order size rules.
The 20 bp diagnostic applies to the active mean. The frozen statistical
decision still requires both the active and active-minus-control tests.

Hourly opens proxy full fills. A candle cannot establish available depth,
queue position, delay or fill probability. Count spread and slippage once
within adverse movement. For empirical review, separate previews from fills,
verify fees and currencies by side and liquidity role, and compare fills
with timestamped quotes for the intended size. Retain partial and missed
orders. No credentials, customer records or venue requests belong here.
