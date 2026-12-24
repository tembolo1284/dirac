# Exact Planck paper request intake

This workspace binds the validated Dirac DAY artifact to Pauli core's
immutable NewOrder, InstrumentSpec and ExecutionScope types.

It creates no approval, reservation, send claim, order registration,
transport or ledger posting.

The reviewed pauli-intent::OrderIntent is Coinbase-specific. Its
destination and fingerprint bind coinbase-spot.

This adapter does not reuse or relabel it.

PlanckPaperIntent is a distinct Dirac intake contract with an explicit
Planck paper scope and its own fingerprint domain.

Do not feed its fingerprint into the Coinbase RiskApproval path.

## Prerequisites and checks

Requires the previous DAY handoff batch and the reviewed sibling
Pauli checkout:

```text
rust-workspace/dirac
rust-workspace/pauli
```

No existing files are replaced.

Generate the new optional workspace lockfile:

```bash
cargo generate-lockfile --offline \
    --manifest-path integrations/planck-intake/Cargo.toml

cargo fmt \
    --manifest-path integrations/planck-intake/Cargo.toml \
    --all

bash scripts/check_planck_intake.sh
```

Expected:

- Ten new Rust tests pass.
- Repeated intake produces identical evidence.
- The independent Python fingerprint/unit oracle passes.

Rust execution must be verified locally. It was unavailable in the
implementation workspace.

## Binding

The caller supplies independently configured:

- Expected run.
- Account, portfolio and venue-instance scope.
- Symbol ID.
- Instrument metadata and version.
- Previously allocated execution IDs.

The library checks:

- Paper/Planck scope.
- Account and run equality.
- Source and receipt freshness.
- Exclusive expiry.
- Instrument identity.
- Exact rational lot/tick unit equality.
- Metadata version.
- Planck u32 quantity and i32 price limits.
- Minimum lot quantity.

It builds BUY + DAY + limit + post_only=false with unchanged quantity
and ticks.

It never converts a bare v1 GTC artifact.

Configuration is not authenticated by construction. The orchestrator
must verify its mapping against the intended paper lab and account.

The example is pinned to the sequence-2 synthetic fixture. It is not
a general command for choosing accounts or placing orders.

## Identity

The fingerprint starts with ASCII:

    dirac-planck-paper-intent-v1

followed by a newline.

For every lexicographically sorted record key:

1. Append its unsigned big-endian u64 UTF-8 byte length.
2. Append the key bytes.
3. Append the value's unsigned big-endian u64 byte length.
4. Append the value bytes.

SHA-256 of those bytes is the paper request fingerprint.

The record binds:

- Outer proposal and model.
- Canonical artifact hash.
- Source sequence and creation/expiry.
- Run and execution scope.
- Leg and client order ID.
- Pauli order encoding.
- Exact units and minimum lot size.
- Instrument version and symbol.
- Post-only setting.

The order_record uses a canonical encoding for fingerprinting.

Its synthetic record sequence 1 is not an actual order-journal
registration.

## Restart and allocation

Example IDs are fictional.

Real orchestration must allocate and persist client IDs durably,
keep IDs stable when inspecting the same attempt, and allocate a new
ID for another economic order.

A different fingerprint does not prevent duplicate economic exposure
by itself.

Evidence JSON is deliberately not accepted as an executable request.

After restart:

1. Reload the validated DAY artifact.
2. Reload the independently trusted mapping.
3. Recover allocated IDs from Pauli's store.
4. Reproduce the request.
5. Verify its record and fingerprint before continuing.

This batch does not implement that store.

Equivalent input JSON layouts normalize to the same canonical artifact
hash. The fixture oracle expects canonical Rust-exported artifact bytes.

ReplayClock means recorded time.

Recheck before later replay stages. Passing that check does not turn
historical input into live data or establish a live approval window.

Any mapping into a current lab clock must be recorded separately and
independently reviewed.

## Next shared milestone

riskrt's Planck gate has its own correlation and execution-fingerprint
contract.

It needs an explicit link from this request to the independently
assessed RiskOrderRef and Pauli's persisted OrderBinding/send claim.

These fingerprints are separate domains. They are not interchangeable
approval tokens.

Pauli's Planck adapter should verify the configured scope, instrument
version, symbol, order and post_only=false before registration.

Wire IDs come from Pauli's durable allocation.

Then run the shared case:

- Buy 10,000 lots.
- Fill 4,000.
- Confirm cancellation of 6,000.

Observe terminal evidence before releasing holds.

Verify recovered buyer cash of $96.40 from $100, BTC credit
0.00004000, no remaining hold, no duplicate posting or send, and a
fresh risk decision for sequence 7.

Those balances are acceptance criteria, not results from this batch.
