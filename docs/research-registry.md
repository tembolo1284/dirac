# Batch 08C research registry

Run bash scripts/research_registry.sh from the Dirac root with a command below.
The default database is ~/dirac-data/research/registry.sqlite3 on this machine.
Use --db PATH before a command for a separate journal. Run init once.
Use strategies to see hypotheses and list to see the latest decisions.

    strategy carry "Funding exceeds hedging and financing costs"
    record RV-001 INCONCLUSIVE MISSING_MARKS "Payment marks missing" \
      --strategy carry --params '{"hold_hours":24}' \
      --revision "$revision" --evidence "$report" --condition "Verified marks"
    decide RV-001 DORMANT DATA_PENDING "Review coverage" --review 2027-06-01
    list --graveyard
    list --due
    list --search carry
    show RV-001
    extract RV-001 recovered.json
    verify
    backup /path/to/new-copy.sqlite3

Use the full Git revision of the research and a nonsecret report up to 16 MiB.
Record the dataset digest, dates, split and assumptions in parameters or evidence.
One record freezes the inputs, original report bytes and first decision together.
Use decide to reassess existing evidence. For changed evidence or parameters
use a fresh ID with --parent RV-001 in the same strategy. Reasons are uppercase
codes. Review dates use UTC. A decision replaces the current review schedule.
Conditions are human reminders. Review never reruns an experiment.

The graveyard includes REJECTED, DORMANT, INVALIDATED and RETIRED.
Missing data alone warrants INCONCLUSIVE. All labels are research metadata.
SQLite triggers deter accidental edits. Anyone with filesystem access could
rewrite the database. Keep verified backups on independent storage.
To check a copy, run with --db /path/to/new-copy.sqlite3 verify.
