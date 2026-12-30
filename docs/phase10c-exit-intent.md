# 10C.1 | Synthetic paper exit review

Run bash scripts/check_exit_intent.sh. The optional Rust workspace owns
the paper format. It replays typed 10A events. Python independently
reconstructs the 15 expected documents from the 10A fixture and checks
every byte. Gate 1 and the DAY order schema stay independent.

The first record binds a plan before any fill. Later records are snapshots
after accepted events. Use one paper owner, one SYN-USD spot package, whole
lots, integer price ticks, UTC milliseconds, zero fees and zero external
allocations. The strategy revision pins the 10B.5 engine. The eventual
publication receipt identifies the producer revision separately.

Encode each object as compact sorted ASCII JSON with no whitespace and
one LF delimiter outside the object. Plan ID is SHA-256 of the JSON array
[FORMAT,"plan",binding]. Decision ID hashes [FORMAT,"decision",plan_id,
trigger] with the same encoding. Bid is [sequence,observed_ms,ticks,synced]
or null. A latched decision retains its ID and initial lots across partial
fills. Use current desired_sale for the remaining economic reduction.
A repeated snapshot never authorizes another sale.

Review::verify compares a single object without the delimiter against
locally reproduced bytes. Supply the expected scope, plan and accepted
events independently. Digests identify inputs and do not authenticate them.
The reference replay is in memory. A durable consumer must persist decisions,
reports and progress before acting. No risk approval or transport exists.

At event 7 the target is 10 while 40 are reserved. At 8 the remaining
30 are reserved with zero confirmed protection. At 10 the old group clears.
Only event 12 restores coverage. Event 15 is flat but unresolved. Event
16 closes the group. Unknown protection freezes additional exposure.

Only the synthetic profile assumes a shared cap. Reject DAY-only support
before entry. No two independent sell orders may substitute. Future riskrt
review must independently check fees, ownership, reserved inventory and
coverage. Pauli must verify capabilities, reconcile working siblings and
recover after interruption. No adapter support is claimed by this fixture.
