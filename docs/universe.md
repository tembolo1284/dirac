# Batch 08G research universe

Run bash scripts/run_universe_08g.sh --prices PRICE_RUN --funds FUNDING_RUN
--pin FUNDING_REPORT_SHA256 --download --replay. The pinned 08B report binds
08A coverage and the baseline manifests. BTC, ETH and SOL use existing ZIPs.
Only ADA, XRP and LINK need new public spot, perpetual and funding archives.
The default runs offline. After interruption repeat with --download to reuse
verified cache entries. No payment API or account credentials are used.

Select a subset with --symbols ADAUSDT XRPUSDT and restrict the inclusive
UTC calendar via --start 2024-01 --end 2025-12. The original three-asset
panel commands keep their original scope. This changes research inputs only.

The root report indexes complete price and fixed eight-hour funding windows
for each selected asset and pair. Only the joint windows for the selected
symbols are materialized. Rerun with a smaller selection for wider coverage.
--price-only still audits funding but omits it from window exports and
eligibility. Never join across excluded months. An unexpected close holds
that asset month. No candles or payment marks are imputed.

Each windows/START_END folder is a Batch 03 input. A fixed schedule alone
does not establish cash flows. Replay compares the root report including
every archived input digest and window report digest. Normalizer sidecars
contain local paths and are outside the comparison. Exit 3 means no joint
window. Exit 1 means an error. No registry decisions or orders are created.
