# Phase 9 | Compare exit timing

Run scripts/run_closeout_09f.sh with --panel RUN08G --walk FIRST09A
--regimes FIRST09B --carry FIRST09C --sha256 PLAN09E_DIGEST --out NEW_DIR.
Use the existing local registry. The command verifies the original 84
decisions against the frozen 09E plan. Later decisions remain in the journal.

Keep each quarterly signal, direction, delay and entry unchanged. Reprice
1, 4, 8, 12 and 24 hours after entry. Within each delay include an event
only if all five modeled results exist. Compare the original training-selected
hold on those same events. Matching uses future data availability and is
only a retrospective diagnostic. The two delays can contain different signals.

- events.csv includes excluded rows and all five funding statuses.
- comparison.csv pools events by series and delay. ALL is event weighted.
- quarters.csv repeats the comparison within each test quarter.
- report.json keeps original selected coverage and hashes the three tables.

All returns are bps per event on absolute entry spot notional. Price1 charges
one bp per fill without carry. Net1 includes modeled funding and carry.
Delta1 is rule minus selected. Positive can still mean a loss. Stress1 doubles
carrying costs. Exact_all in the tables covers only the matched rows for that
rule. A verified interval with no payment is exact. Any proxy prevents an
exact group mean. Missing cash flows stay blank. No new hypothesis tests.

Assume simultaneous fills at hourly opens. No spread crossing, slippage,
queueing, partial fills, capital allocation or portfolio P&L is modeled.
The seven quarters have been examined. Reserve fresh data for confirmation.

## Phase 10 proposal

Fingerprint a versioned exit policy with the entry. Compare fixed targets,
partial profit-taking, trailing protection, time limits and thesis failure.
Test ambiguous bars using both possible paths or finer observations.
Dirac owns the decision, riskrt checks exposure and Pauli reconciles orders.
In the first paper case 40 of 100 lots fill and the other 60 cancel. After
selling 10, reconcile the remaining 30 and independently check stop coverage.
Handle late fills, duplicate reports and restart before testing spread unwinds.
