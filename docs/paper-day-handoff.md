# Explicit DAY-limit paper handoff

This is Dirac's proposal-contract step toward the shared paper loop.

It does not complete the riskrt/Pauli/Planck integration and does not
submit anything.

The inspected Pauli Planck adapter accepts DAY limits with
post_only=false. It rejects post-only orders and other time-in-force
values.

Existing Dirac v1 requests post-only GTC and must not be silently
reinterpreted.

## Versioning

V1 code, serialization and identity remain unchanged.

V2 generation is an explicit call to DayHandoff::propose. It is not a
transport fallback or v1 importer.

The v2 decoder rejects a bare v1 artifact. The v1 decoder rejects v2.

V2 retains a nested recorded_basis v1 document to reuse deterministic
price/provenance reproduction.

That nested document is NOT the order to send.

The outer instruction is limit-day, post_only=false. The outer model
and proposal ID are distinct.

Consumers must use the reproduced DayProposal.

The v2 ID hashes these newline-delimited fields, with a trailing newline:

1. V2 schema.
2. V1 basis proposal ID.
3. V2 model.
4. Environment.
5. Venue.
6. Purpose.
7. Input mode.
8. Side.
9. Instruction.
10. Literal false.

The v1 basis ID already binds dataset bytes/identity, run, account,
sequence, model, units, quote, configuration, creation and expiry.

These identifiers provide integrity and reproduction. They are not
authenticated execution authorization.

## Verification

```bash
cargo fmt \
    --manifest-path integrations/paper/Cargo.toml \
    --all

bash scripts/check_paper_handoff.sh
bash scripts/check_paper_day.sh
```

No dependency or lockfile change is needed.

The new Rust tests cover:

- Explicit version separation.
- Instruction tampering.
- Bound identity and scope.
- A distinct sequence-7 proposal.
- Stale source age.
- Replay-clock rollback.
- Exclusive expiry.

The Python oracle independently checks both identities, fixture units,
and expected $3.60 arithmetic.

It is a fixture oracle, not the Rust domain decoder.

## Time

Reproduction uses no wall clock.

check_replay takes recorded replay time and checks source age, receipt
age, clock ordering, and exclusive expiry.

Reproducing an expired historical artifact remains valid for
inspection. Admitting it at a later replay instant can fail.

require_live_source always rejects this recorded artifact.

Resetting timestamps or reusing an old artifact with the process clock
does not create a live data path.

A future paper runner may map recorded time to a separately recorded
lab clock. That mapping must not rewrite the proposal or bypass
independent risk review.

## Shared case

fixtures/paper-loop-case.json specifies:

- Sequence 2.
- A 10,000-satoshi buy limit.
- Price 9,000,000 ticks, or $90,000/BTC.
- A 4,000-satoshi fill.
- Cancellation of the remaining 6,000.

One lot is one satoshi. One tick is $0.01 per BTC.

Zero simulated fees imply:

- Cash debit: $3.60.
- BTC credit: 0.00004000.
- Starting cash: $100.
- Final cash: $96.40.

Zero final holds, duplicate postings, and duplicate submissions are
EXPECTED acceptance criteria.

This batch does not claim to have observed them.

## Remaining cross-project work

Pauli needs explicit v2 intake mapping to an immutable Planck paper
intent:

- BUY.
- DAY limit.
- post_only=false.
- Quantity 10,000.
- Price 9,000,000.
- Exact instrument units.

Persist the outer proposal ID alongside:

- Pauli intent fingerprint.
- Allocated client order ID.
- Risk decision.
- Reservation.
- Send claim.
- Order and fills.

Do not submit recorded_basis or associate the outer ID with the old
GTC instruction.

The current riskrt two-sided matching lab is useful but uses a
different hardcoded price/size scenario and does not consume Dirac
artifacts.

Extend it to independently validate the exact v2-derived intent and
the shared fixture.

Retain reservation coverage until verified terminal cancellation.

Restart and duplicate evidence must not change balances or cause sends.

Sequence 7 requires a new independent risk decision even when its
price and size match sequence 2.

Only after that succeeds should the integrated report claim linked
proposal/risk/reservation/order/fill identities and recovered
cash/BTC/holds.

No live work is authorized by this paper artifact.
