# Funding history for the Dirac price windows

Run bash scripts/run_funding_08b.sh --prices PATH --download --replay
with the Batch 08A run containing coverage.json and windows.json.
Omit --download to require a verified local cache. The default root
is ~/dirac-data/batch08b. Each attempt creates a new run.
Keep the cache and both input and output reports for reproducibility.

The all/ directory retains every observed rate. The panel report lists
monthly interval changes, missing and extra eight-hour slots, sign counts
and simple sums in basis points. A rate sum is neither a compounded
return nor realized funding. Archived event timestamps remain unchanged.

The joint windows require every symbol to have exactly the UTC eight-hour
schedule within the existing five-second tolerance. A month with missing
slots or another cadence breaks the joint window. A hold is a compatibility
decision, not a rejection of the underlying strategy. For example,
SOLUSDT in November 2022 has two-, four- and eight-hour records.

Pass one exported window to --batch03 and its funds/ directory to --funds.
Restart statistics at each boundary. Use --marks DIR only for saved,
authorized SYMBOL.json arrays. Marks require exact symbol, time and rate
agreement. Unavailable cash amounts stay null. No payment API is queried.
Replay compares the panel digest including the hashes of each window
report. Absolute paths in normalizer sidecars are outside this comparison.
