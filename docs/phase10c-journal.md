# 10C.2 | Restarting a synthetic exit review

Run `bash scripts/check_exit_intent.sh`. Each of the six partial-policy
scenarios is an alternative history of the same synthetic package.
The original no-argument acceptance example and 15 reviews are unchanged.

Use one local Linux owner with a private fresh directory on a filesystem
supporting exclusive creation and file and directory sync. Each operation
replays at most 256 records including the plan. Keep the last acknowledged
SHA-256 tip and pending input independently. Stop on I/O error or mismatch.
A new directory is never a recovery strategy.

Record i is the four-digit decimal index plus .rec. Its three LF-terminated
lines are `dirac-exit-log-v1 i previous`, the normalized 10A event with
absolute times, and the complete 10C.1 review. Genesis uses - and plan.
The next tip hashes all bytes. Record indices are independent of event IDs.
An exact retry uses the original ID and content. Never assign a fresh ID
to the same fill. This assumes stable upstream identifiers.

After a lost reply, resubmit the identical command with its prior tip.
Only one matching unacknowledged extension is accepted. Duplicates return
the current snapshot without appending. A torn record blocks recovery
until independent reconciliation. Digests detect drift relative to a
trusted checkpoint. They cannot authenticate a writer or fence copies.

This is bounded offline replay. A snapshot or decision ID grants no sale.
No dispatch, approvals, external checkpoint service or venue access.
The process tests simulate interruption between calls and damaged files.
They do not establish power-loss behavior of a particular storage device.
