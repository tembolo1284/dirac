# Experiment fingerprints

Use scripts/research_registry.sh preflight before a study. Supply --strategy,
--revision (full research Git ID) and --spec FILE to preflight or record.
Copy fixtures/experiment-v1.json and replace its synthetic inputs first.
Supply the digest of the actual input dataset or a deterministic manifest,
never a pathname. The fixture digest covers the text "synthetic fixture"
with a trailing LF. Dirac compares declared inputs and does not authenticate
the supplied digest, method or revision.

Use a stable method ID, ordered instrument legs and UTC dates with an exclusive
end. Set split to null for an unsplit study. Include all model assumptions in
entry, exit, costs_bps and optional settings. Use consistent units, field names
and explicit defaults. Keep labels and results in decision notes or evidence.

The design hash covers all fields in a v1 spec. The run fingerprint adds the
Git revision. Strategy aliases, trial IDs, outcomes and evidence paths are
outside that identity. Keys are sorted, arrays keep order, integral numeric
forms agree and lossy floating-point inputs fail. Strings are case sensitive.
Legacy --params JSON without this schema is compared within its strategy only.

NEW means no matching design. CHANGED_REVISION reports related results and
allows recording. DUPLICATE lists exact matches with their current decisions.
Preflight is read-only. Record repeats the check under the SQLite write lock.
To deliberately repeat, supply --parent with an exact ID from the same strategy
and explain why in the note. REPEAT retains both trials. Use decide instead
when only the interpretation changes. Review dates never bypass the check.

No migration is needed. The CLI derives hashes from stored inputs on each
lookup, scanning metadata linearly. Use the updated CLI for all writers.
Older software and direct SQL writes bypass this application-level check.
