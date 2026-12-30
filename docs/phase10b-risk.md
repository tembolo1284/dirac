# 10B.4 | Minute exit risk

Run dirac_research.minute_risk with --pub PUB10B3 --pin SHA256SUMS_DIGEST
--panel RUN08G --closeout FIRST09F --cache SPOT_CACHE --out NEW_DIR.
Reuse the original entries, hourly caps and deadlines. Check the archive
manifest, 96 fingerprints, every fill set, all return bounds and the
published tail preview. No network access or refitting.

- risk.csv gives event-weighted bps on absolute entry spot notional. Fee
  is bp on traded notional. Lo and hi select per-entry return extrema.
  Worst is the minimum return. VaR is the negative nearest-rank lower
  return quantile. ES negates the worst 5% or 1% mean with fractional
  boundary weight. Positive risk means a loss. Small groups can give the
  single worst observation. Asset and fold slices and omissions use fee 2.
- paths.csv records each terminal alternative, with H or L first at each
  constrained minute offset. Other offsets allow either order. Surviving
  branches merge only if state, fills, cash, peak and minimum price agree.
  Alternative rows have no probability weights.
- pairs.csv compares net returns on compatible minute orders within one
  entry. Saved and added measure losses avoided and incurred. Extra and
  forgone measure gains acquired and surrendered. Each magnitude averages
  over all entries. Bound each metric separately. Helped, hurt and tied
  require the same verdict on every compatible path. Other cases vary.
- quality.csv bounds each metric separately. MFE and MAE track price until
  flat. Peak marks residual lots plus realized proceeds before costs.
  Giveback is peak minus gross. Capture averages positive-part gross over
  peak for entries with strictly positive peak on every path. Partial and
  gap columns count entries. Adverse gaps exclude target improvements.

Overlapping entries can require incompatible paths across events. These
are exploratory sensitivities on examined quarters. No portfolio P&L,
actual stop guarantee, independent confirmation or order authorization.
