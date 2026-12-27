# Five-year price history

Run bash scripts/run_history_08a.sh --download to acquire missing monthly
archives or --offline to rebuild from the local cache with no requests.
Scope is January 2021 through December 2025 UTC, hourly BTCUSDT, ETHUSDT
and SOLUSDT spot and USD-M perpetual candles. No credentials or orders.

The default root is ~/dirac-data/batch08a. Each attempt has its own run
directory. Cached ZIP and checksum pairs are validated before reuse.
The cache pins the original download. It does not poll for revisions.
Use --root with a fresh directory for a separate acquisition.

Collection stops on a failed request or corrupt archive. Inspect failure.json.
After a transient interruption, rerun --download to reuse verified pairs.
Do not retry a denied request or replace missing data with synthetic bars.

A finished audit writes coverage.json. Exit 3 means calendar gaps. Exit 1
means a collection or validation failure. Only a complete audit and successful
comparison produce the Batch 03 compatible report.json. Pass its directory
to scripts/run_convergence.sh --batch03. Funding is deferred to Batch 08B.

Batch 08A records specific off-grid spot closes in each affected manifest
and coverage.json. Replay verifies the exact exclusions. Original archives
are unchanged. No values are filled in. Other close-time errors still stop.
On exit 3, windows.json lists the months excluded from joint analysis and
the reports in windows/. Each report covers a contiguous set of complete
months shared by all three assets. Restart each study at each boundary.
