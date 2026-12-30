"""Reproduce the synthetic paper review stream from the original 10A fixture."""
import sys
from hashlib import sha256
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root/"scripts"))
from verify_exits import SpotPlan, State, fp, replay, require, strict_json

FORMAT = "dirac-paper-exit-review-v1"
REV = "e79f2c7b0b6565bc8187c88025f0f6a369cb1e542fbac00ea3d5f071bcf5c6cb"


def digest(*parts):
    return sha256(fp.encode([FORMAT, *parts]).encode()).hexdigest()


def expected(case="acceptance"):
    c = strict_json(root/"fixtures/exit10a.json")

    plans = {
        k: SpotPlan.parse(c["entry"], {**c["exit"], **v})
        for k, v in c["variants"].items()
    }

    rows, _, _ = replay(
        plans, (root/"fixtures/exit10a.txt").read_bytes()
    )

    p = plans["partial"]

    binding = dict(
        environment="paper",
        venue="synthetic-linked-v1",
        run_id="paper-10c1",
        account_id="synthetic-001",
        package_id="partial-001",
        plan_version=1,
        strategy_revision=REV,
        instrument="SYN-USD:spot",
        metadata="synthetic-v1",
        risk_policy="fixture-only-v1",
        base_fee_lots=0,
        other_allocations_lots=0,
        entry=p.entry(),
        exit=p.exit.spec()
    )

    plan_id = digest("plan", binding)

    history = [(0, "", State(now=p.created_ms))]
    history.extend(
        (int(x[3]), x[4], State(*x[6:-3]))
        for x in rows
        if x[0] == case and x[5] in ("ok", "stale")
    )

    decision = None

    for i, command, s in history:
        if not s.decision:
            decision = None

        elif s.decision == i:
            _, _, kind, *args = command.split()
            bid = None

            if kind == "bid":
                seq, ms, ticks, synced = map(int, args)
                bid = [seq, p.created_ms+ms, ticks, bool(synced)]

            trigger = dict(
                event_id=i,
                now_ms=s.now,
                reason=s.signal,
                bid=bid,
                initial_lots=s.desired_sale
            )

            decision = dict(
                id=digest("decision", plan_id, trigger),
                trigger=trigger
            )

        n = s.bought-s.sold

        inv = dict(
            bought=s.bought,
            sold=s.sold,
            open=n,
            reserved=s.reserved,
            unreserved=n-s.reserved,
            protected=s.covered,
            shortfall=n-s.covered,
            desired_sale=s.desired_sale,
            desired_remaining=n-s.desired_sale
        )

        yield dict(
            schema=FORMAT,
            execution_authorized=False,
            plan_id=plan_id,
            binding=binding,
            decision=decision,
            inventory=inv,
            event_id=i,
            now_ms=s.now,
            deadline_ms=s.deadline,
            entry_state=s.entry,
            generation=s.generation,
            group=s.order,
            phase=s.phase,
            high_ticks=s.high,
            feed_sequence=s.seq,
            gap_since_ms=s.gap_since,
            gap_ms=s.gap_ms,
            breached=bool(s.breached),
            freeze=bool(s.freeze_and_reconcile),
            closed=s.entry == "done" and n == 0 and s.phase == "none"
        )


def verify(path):
    rows = list(expected())
    data = path.read_bytes()

    require(len(rows) == 15 and len(data) <= 65536, "review coverage")

    for row, line in zip(
        rows, data.splitlines(keepends=True), strict=True
    ):
        require(
            line == (fp.encode(row)+"\n").encode(),
            f"wire drift at event {row['event_id']}"
        )

    print("Plan", rows[0]["plan_id"])
    print("event signal open reserved protected desired shortfall freeze closed")

    for row in rows:
        x = row["inventory"]

        signal = (
            row["decision"]["trigger"]["reason"]
            if row["decision"] else "-"
        )

        print(
            row["event_id"], signal,
            x["open"], x["reserved"], x["protected"],
            x["desired_sale"], x["shortfall"],
            int(row["freeze"]), int(row["closed"])
        )

    print("PASS: 15 matching paper reviews. Execution authorized false.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
