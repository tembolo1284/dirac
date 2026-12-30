# 10B.3 | Minute spot replay

Run dirac_research.minute_study with --paths PUB10B1 --prior DIGEST1
--robust PUB10B2 --pin DIGEST2 --panel RUN08G --closeout FIRST09F
--cache SPOT_CACHE --out NEW_DIR. Use --fetch to obtain missing monthly
spot archives. Verify checksums and require 60 consecutive candles with
exact aggregate OHLC per requested hour. Reuse the original deadline open.

All 1,025 long spot entries retain their original exits and hourly target
capacity. Evaluate both extrema orders each minute. Merge equal surviving
states only for fill and cash diagnostics. Keep distinct completed fills.
Intraminute extrema order and execution at modeled prices remain assumptions.

Events show fill tuples (minute offset, reason, lots, ticks, gap) and
ambiguous minute offsets. Resolved and retained split previously ambiguous
entry-rule pairs. Introduced counts newly ambiguous pairs. Novel counts
pairs with a new fill sequence after projecting minute offsets to hours.
Below and above compare net2 with the original hourly extrema. Comparison
means are event weighted in bps at 1, 2 and 5 bp per traded notional.
Hours and minutes count symbol-time observations independently of entries.

No fitting, independent confirmation, venue fills or portfolio returns.
The 96 design previews bind the parent settings and minute data manifest.
Use the reviewed commit for run fingerprints. Keep the registry unchanged.
