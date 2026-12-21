# Reproducible paper proposal handoff

## Integration deliverable

This batch makes Dirac's controlled paper proposal portable.

The artifact contains enough input and configuration to reproduce the
proposal independently.

It is not a risk approval, order submission request, or live execution
credential.

## Setup

The paper workspace now also uses serde and serde_json.

Update its lockfile after changing the manifest:

```bash
cargo generate-lockfile \
    --offline \
    --manifest-path integrations/paper/Cargo.toml

cargo fmt \
    --manifest-path integrations/paper/Cargo.toml \
    --all

bash scripts/check_paper_handoff.sh
```

Commit the updated integration lockfile.

## Artifact contents

The document includes:

- Local artifact schema version.
- Explicit paper environment and Planck destination.
- Controlled-scenario purpose.
- Fixed instruction and side.
- Recorded-replay input mode.
- Model version.
- Expected run and account scope.
- Dataset identity and SHA-256.
- Stream identity and generation.
- Instrument specification and version.
- Full strategy configuration.
- Selected source sequence.
- Proposal identity.
- Quantity, limit, and validity window.
- Embedded recorded input.

Integer amounts, versions, quantities, and timestamps are encoded as
canonical decimal strings.

Unknown fields and unsupported schema or environment values are rejected.

## Reproduction

Loading an artifact:

1. Checks document size and schema.
2. Validates exact numeric encodings.
3. Reconstructs the source and instrument definitions.
4. Verifies the embedded dataset checksum.
5. Validates the complete recorded quote sequence.
6. Finds the selected source sequence.
7. Runs the same model and configuration.
8. Compares the resulting identity and order constraints.

A selected observation that no longer produces a proposal is rejected.

`reproduce_for` additionally requires the expected run and account,
supplied independently by the consumer.

## Commands

Create an output directory:

```bash
mkdir -p artifacts/paper-handoff/manual
```

Export:

```bash
cargo run \
    --offline \
    --locked \
    --manifest-path integrations/paper/Cargo.toml \
    --example paper_handoff \
    -- export artifacts/paper-handoff/manual/proposal.json
```

Inspect and reproduce:

```bash
cargo run \
    --offline \
    --locked \
    --manifest-path integrations/paper/Cargo.toml \
    --example paper_handoff \
    -- inspect \
    artifacts/paper-handoff/manual/proposal.json \
    paper-run-001 \
    paper-account-001
```

## Storage semantics

The store creates new files exclusively.

- A new path returns Created.
- Identical validated content returns AlreadyPresent.
- Different content at the same path returns a conflict.
- Damaged existing content is not overwritten.
- Oversized files and nonregular existing paths are rejected.

The store syncs file content and the parent directory.

A write or synchronization failure may leave an incomplete or complete
file. Inspect the existing artifact before deciding how to recover.
Do not assume an error proves that no file was created.

Readers validate the complete document, so an incomplete file is not
accepted as a valid proposal.

This is not an atomic rename-based publication protocol. Consumers must
handle a file that is still being written by rejecting or retrying it.

The artifact directory is assumed to be a controlled local workspace.
This storage helper is not an adversarial filesystem security boundary.

## Authority boundary

Reproducibility and checksums establish internal consistency.

They do not authenticate the producer, prove market observations are
genuine, or prevent a caller from constructing another internally
consistent proposal.

No approval is embedded.

No venue transport is called.

The artifact has no single-use execution semantics. Those remain the
responsibility of the risk and execution journals.

## Contract status

`dirac-paper-handoff-v1` is a local offline integration artifact.

It is not a new shared contracts repository or a public service API.

When process boundaries are introduced, map validated domain values
into the agreed versioned contracts. Do not expose internal journal
enums or treat this JSON as an unreviewed execution API.

## Next consumer

The paper orchestrator should:

1. Supply the expected paper run and account.
2. Load and reproduce the artifact.
3. Map the instrument to the actual Planck product specification.
4. Construct an environment-bound immutable paper intent.
5. Obtain the applicable independent risk reservation.
6. Continue through the existing order lifecycle.

The inspected archived riskrt-Pauli adapter still requires
`coinbase-spot`. It must not be reused by relabeling this proposal.

Inspect the current Planck adapter and risk interfaces before
implementing that mapping.

## Shared milestone still outstanding

A successful handoff does not complete the full paper slice.

The shared acceptance test still requires:

- Approved paper intent.
- Partial fill.
- Cancellation of the remainder.
- Exact portfolio and reservation application.
- Duplicate evidence with no accounting change.
- Restart recovery.
- Correct admission of the next paper order.
