# Batch 09E research journal preview

Run scripts/run_journal_09e.sh with --carry FIRST09C --robust FIRST09D
--sha256 REPORT09D_DIGEST --revision FULL09D_GIT_ID --out NEW_DIRECTORY.
The command replays 09D and verifies the input and output hashes. It
backs up the registry to a new preview.sqlite3 and imports into that copy
twice. The second pass must add zero records. The source stays read-only.

Each series and delay has two scopes. Model records use the 09D primary
7-day two-sided Holm tests on usable events. Reject only negative means
with adjusted p at most 0.05. Missing tests are inconclusive. Other
results need research. The June 28, 2027 review is a reminder only.

Exact records ask whether full-sample economics can be evaluated without
proxies or exclusions. Any proxy, ambiguous timing or gap prevents that
conclusion. A complete record still requires review. The covered subset
can include holds with no payment. Price-only results are benchmarks.
There are 42 primary tests even though the two scopes produce 84 records.

Read index.csv for decisions and plan.json for the deterministic import plan.
Each evidence blob includes both scopes, input hashes,
the seven selected z and hold settings, costs, statistics and quarters.
The research revision refers to the 09D release. The spec identifies
the method and dataset. Fitted choices and outcomes stay in evidence.

Use scripts/research_registry.sh --db PREVIEW followed by list --graveyard,
show ID, extract ID NEW_FILE or preflight --strategy delayed-premium-walk
--revision FULL09D_GIT_ID --spec PREVIEW_DIR/specs/FINGERPRINT.json.
Reimport preserves later decisions. Conflicting evidence aborts the batch.
These exploratory records never authorize execution.
