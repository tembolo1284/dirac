# Dirac roadmap

Follow the [Faraday integration design](../../faraday/docs/integration_design.md)
for cross-project priorities. Revision 0.5 keeps one gate active at a time.

## Gate 1 — Direct paper intake

Dirac publishes two deterministic BTC-USD DAY proposals. riskrt reads the
unchanged v2 bytes with Dirac's decoder and checks scope and replay time.
Intake creates no reservation. The v1 record supplies provenance only.

Use the [Gate 1 checklist](gate1.md) to verify the files in a committed
checkout and record the riskrt result. The local Planck intake example
remains a regression test. Its demo identifiers stay out of the paper run.

## Gates 2 and 3 — Paper execution and recovery

Keep the two exports, their digests and the paper API stable. Faraday owns
the pinned run. The coordinator stays in riskrt. Pauli owns durable order
identity, transport and recovery.

- Gate 2 checks both buyer balances, client restart and duplicate delivery.
  Sequence 7 receives a separate review and never reaches the venue.
- Gate 3 checks venue restart while 6,000 lots remain open. A change of
  epoch blocks recovery unless the agreed continuity checks pass.

## Later integration

Gate 4 covers market data recovery, logging and distributed runs. Gate 5
covers the remote desk. Live trading requires separate authorization.

## Relative-value research

Keep research independent of the paper contract, order registry and ledger.
Retain the [offline baseline](milestone-1.md) and run `bash scripts/check.sh`
for changes to the core workspace.

1. Validate quote quality and synchronized spot and derivative history.
2. Attribute spread returns to basis, funding, financing, fees, slippage
   and collateral. Keep missing marks and censored positions explicit.
3. Evaluate dated carry, calendar spreads and options parity with realistic
   margin, hedge and settlement assumptions.
4. Compare adaptive allocation with simple baselines out of sample after
   costs and capital requirements.
