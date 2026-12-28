# Historical evidence archive

Run bash scripts/archive_research.sh to inventory top-level reports in the
original Dirac artifacts, home-directory Batch 03 through 08 worktrees and
the two historical panel folders. No network access is used by the importer.
Use --plan NEW_FILE for an exclusive JSON inventory. Missing upstream report
digests are listed under unresolved. Links cover batch reports, including the
08B coverage reference. Window exports, raw archives and API responses are
outside this inventory. A valid envelope does not prove the research results.

To import, use --db EXISTING_COPY --apply PLAN_SHA256. The tool rescans the
sources, checks the plan digest and imports in one transaction. The initial
rehearsal targets a verified copy. Review the plan and keep an independent
backup before a later permanent import. Keep report locations intact.

One archive record represents one distinct byte sequence. Copies share an ID.
The archive uses legacy parameter scope with evidence hashes, separate from
new economic specs. The revision points to the published batch as a reference.
The actual producer commit is unknown. These records preserve history for
review. They do not classify a strategy as profitable, rejected or approved.
Missing marks or historical gaps remain inconclusive. Reimport preserves
later decisions. Extract by passing the ARCH ID to research_registry.sh extract.
