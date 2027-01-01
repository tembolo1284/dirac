# Coinbase BTC-USD hourly audit (2B)

Run `python -m dirac_research.coinbase_audit RAW INVENTORY_SHA256 NEW_DIRECTORY`
with the research package on PYTHONPATH. Use the original sealed inventory pin.
Exit 0 means clean, 3 means review the recorded issues. Other errors stop the
audit. Use only completed runs with matching digests from two offline passes.

Input order is UTC start in Unix seconds, low, high, open, close, volume.
A candle covers [start_ms, end_exclusive_ms). Its close is known at the end.
Prices and volumes use exact decimals. The output uses fixed notation with the
same magnitude guard as history.number. Invalid schema or integrity stops the run.

A timestamp belongs to the unique request whose half-open window contains it.
Compare every copy before accepting the owner's row. An identical end-boundary
copy is expected and discarded. Earlier or later spill prompts review.
A spill alone cannot fill a gap. Quarantine conflicting values, repeats within
a page, off-hour timestamps, nonpositive or inconsistent prices and negative
volume. Hold zero volume separately for review. Never interpolate.

hours.csv contains usable hours in time order. exclusions.csv gives each omitted
row's page, one-based position and reasons. report.json identifies missing
hours, required gaps and every affected Monday in UTC milliseconds. A gap
outside the 781 required hours can leave weekly coverage complete. Any missing
required hour blocks the full historical sample. No research verdict is issued.
