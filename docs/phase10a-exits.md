# Phase 10A | A position with a declared exit

Dirac binds a synthetic long spot entry to a validated exit policy before
the first fill. Run `bash scripts/check.sh` for the complete offline check.
For a separate trace in a new directory, run the following from Dirac.

```bash
out=$(mktemp -d "$HOME/dirac-data/exit10a.XXXXXXXX")
"${PYTHON_BIN:-$HOME/rust-workspace/dirac/.venv/bin/python}" scripts/verify_exits.py --out "$out/first"
```

The trace is synthetic. No venue, account, risk approval or order adapter
participates. Gate 1, basis proposals, the original momentum strategy and
the Phase 9 journal keep their existing contracts.

## Declare a strategy

The Rust module `dirac_strategy::exit` and Python module
`dirac_research.exit_policy` pair a SpotPlan with an ExitPolicy. The
version is `dirac.spot-exit.v1`. A plan has one owner and one instrument.
The fixture uses a buy limit of 1,000 ticks for 100 lots. Entry fills are
at that limit. A fresh synchronized bid drives the economic decision.
The caller supplies normalized UTC milliseconds and a monotonically
increasing feed sequence. The synchronization flag comes from the feed.
A clock event can enforce time limits even when market data goes stale.

| Field | Rule |
|---|---|
| stop_ticks | Trigger at or below entry limit less this distance. |
| target_ticks | Trigger at or above entry limit plus this distance. Zero disables profit-taking. |
| take_lots | Zero takes the whole position on a target. Otherwise take at most this many lots cumulatively across fills. |
| trail_ticks | Once the fixed slice has filled, compare the bid to the best eligible bid since the first fill minus this distance. Zero disables trailing. |
| thesis_bid_ticks | Optional absolute bid floor above the stop. Zero disables the thesis check. |
| hold_ms | Deadline is first confirmed fill time plus this duration. |
| max_age_ms | Ignore stale and unsynchronized prices for triggers and the high-water mark. Reject future timestamps, time reversals and non-increasing sequences. |
| max_gap_ms | Freeze new exposure on any shortfall under a protective policy. Latch a breach when a continuous gap reaches this duration, including at an acknowledgement. |

On one event the priority is stop, trail, thesis failure, deadline, target.
A full exit decision stays latched until flat. A target may be superseded
by a full exit. The decision ID is the triggering event ID within the case.
Desired sale is an economic reduction, even when inventory is already
reserved. It grants no authority to place a second sell. Fills are separate
facts that can arrive before acknowledgement or during a cancellation.

Only the one- and four-hour research controls omit protection in this
fixture. They still report uncovered quantity. These controls do not test
profitability. The two ordered paths high_then_low and low_then_high show
why an hourly high and low alone cannot establish a unique execution path.
Do not infer an intrabar sequence from an hourly candle.

## Reconcile one synthetic package

Read `fixtures/exit10a.json` for the base plan and overrides. Each row of
`fixtures/exit10a.txt` gives an event ID, receive time relative to the
creation timestamp, event name and arguments. The last six columns give
the independent expected status, open lots, reserved lots, protected lots,
signal and desired sale. The verifier sends expanded integers to the Rust
example. Both implementations validate the numeric plan and replay all
events independently. The Python loader validates the fixed JSON terms.
The verifier compares every state field after each event and each restart.

| Event | Meaning |
|---|---|
| buy N, cancel_entry, entry_done N | Confirm a fill, request cancellation, then confirm the exact unfilled remainder. |
| bid SEQ MS TICKS SYNC, clock | Observe a price or advance the clock. MS is also relative to creation. |
| stop, linked, profit, reduce | Reserve one group with a new sequential generation and quantity. A linked group presumes a guaranteed shared sell cap. Unlinked competing siblings are refused. |
| ack G C, reconfirm G C | Confirm generation G and explicit protective coverage C. A profit-only order can confirm zero protection only. |
| cancel G, lost G | Retain all remaining reservations while coverage becomes uncertain. |
| take G N, stopped G N, reduced G N | Confirm a sale. Recheck the remaining group before trusting protection. |
| clear G | Authoritative confirmation that the entire group, including siblings, has no working quantity. |
| restart | Discard the projection and rebuild from the same plan and accepted event prefix. |

Open lots equal confirmed buys minus confirmed sales. Reservations cover
pending, working, canceling and uncertain exits. Only one sell group may
exist. Each accepted transition checks that confirmed coverage fits inside
the reservation and that the reservation fits inside inventory. The group
generation prevents an old acknowledgement from releasing a replacement.
A retry reuses the same event ID and content. Rejected observations leave
the clock, inventory and replay history unchanged.

In the acceptance case, cancellation of 60 preserves the 40 filled lots.
Selling 10 leaves 30 reserved and zero confirmed protection. Clearing the
old group releases the reservation. A new stop reserves 30 and its
acknowledgement restores protection. The initial and subsequent gaps each
last four synthetic milliseconds. A trailing signal alone changes no lots.
A terminal sell still requires sibling reconciliation before closure.

## Research identity and evidence

The runner writes states.csv, the normalized event inputs, four complete
registry specs and report.json. Each spec uses the existing
`dirac.experiment.v1` format. The one-hour lookback field satisfies the
registry schema. This scripted fixture consumes no lookback observations.
Only exit terms differ across the four designs. Registry preflight reports
`other_exits` when all non-exit inputs match. A changed policy has a new
design. Use the existing same-strategy parent link for a revised trial.
Preflight does not create a relationship or change any decision by itself.

A development preview emits design hashes only. Once a clean 10A commit
exists, pass `--revision "$(git rev-parse HEAD)"` to the verifier for the
revision-bound fingerprints. Use that same revision for registry preflight.
Keep execution evidence, case labels and trial IDs separate from the policy.
There is no registry migration and the verifier never writes to the journal.

## Next boundary

The journal here is an in-memory reference. Replay checks deterministic
reconstruction only. The synthetic example assumes no fees or other
inventory owners. A stop acknowledgement cannot guarantee execution.
Phase 10B compares exits on identical entries with costs, path ambiguity
and gap exposure. Keep the seven examined quarters exploratory. Reserve
fresh observations for confirmation and retain the original 09E decisions.

Before 10C paper execution, bind package, strategy revision, plan version,
account, instrument metadata and risk policy to durable evidence. Maxwell
provides sequenced observations. Dirac owns the economic decision. riskrt
independently checks inventory, reservations and exposure. Pauli verifies
venue capabilities, reconciles actual orders, fills, fees and siblings,
and recovers after a crash. Unsupported plans must be declined before
entry. Package valuation, hedging and residual exposure belong to later
multi-leg tests with FerrumQuant and the other components.
