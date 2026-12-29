//! Read normalized synthetic cases from verify_exits.py. Emit state after every row.
use dirac_strategy::exit::{Event, ExitPolicy, Group, Input, Replay, Report, SCHEMA, SpotPlan};
use std::io::{self, BufRead};

fn number(s: &str) -> Result<u64, &'static str> {
    s.parse().map_err(|_| "expected unsigned integer")
}

fn start(fields: &[&str]) -> Result<Replay, &'static str> {
    let [
        "plan",
        SCHEMA,
        lots,
        limit,
        created,
        stop,
        target,
        take,
        trail,
        thesis,
        hold,
        age,
        gap,
    ] = fields
    else {
        return Err("expected v1 plan");
    };
    Replay::new(SpotPlan {
        lots: number(lots)?,
        limit_ticks: number(limit)?,
        created_ms: number(created)?,
        exit: ExitPolicy {
            stop_ticks: number(stop)?,
            target_ticks: number(target)?,
            take_lots: number(take)?,
            trail_ticks: number(trail)?,
            thesis_bid_ticks: number(thesis)?,
            hold_ms: number(hold)?,
            max_age_ms: number(age)?,
            max_gap_ms: number(gap)?,
        },
    })
}

fn event(fields: &[&str]) -> Result<Event, &'static str> {
    let [id, now, kind, rest @ ..] = fields else {
        return Err("expected event");
    };
    let args = rest
        .iter()
        .map(|s| number(s))
        .collect::<Result<Vec<_>, _>>()?;
    let input = match (*kind, args.as_slice()) {
        ("buy", &[n]) => Input::Buy(n),
        ("cancel_entry", []) => Input::CancelEntry,
        ("entry_done", &[n]) => Input::EntryDone(n),
        ("clock", []) => Input::Clock,
        ("bid", &[sequence, observed_ms, ticks, sync]) if sync <= 1 => Input::Bid {
            sequence,
            observed_ms,
            ticks,
            synchronized: sync == 1,
        },
        (name @ ("stop" | "linked" | "unlinked" | "profit" | "reduce"), &[generation, lots]) => {
            let group = match name {
                "stop" => Group::Stop,
                "linked" => Group::Linked,
                "unlinked" => Group::Unlinked,
                "profit" => Group::Profit,
                _ => Group::Reduce,
            };
            Input::Reserve {
                generation,
                group,
                lots,
            }
        }
        (name, [generation, more @ ..]) => {
            let report = match (name, more) {
                ("take", &[n]) => Report::Take(n),
                ("stopped", &[n]) => Report::Stopped(n),
                ("reduced", &[n]) => Report::Reduced(n),
                ("ack", &[n]) => Report::Ack(n),
                ("cancel", []) => Report::Cancel,
                ("lost", []) => Report::Lost,
                ("reconfirm", &[n]) => Report::Reconfirm(n),
                ("clear", []) => Report::Clear,
                _ => return Err("unknown report"),
            };
            Input::Update(*generation, report)
        }
        _ => return Err("unknown event"),
    };
    Ok(Event {
        id: number(id)?,
        now: number(now)?,
        input,
    })
}

fn main() -> Result<(), String> {
    let mut current = None;
    for line in io::stdin().lock().lines() {
        let line = line.map_err(|e| e.to_string())?;
        let fields: Vec<_> = line.split_whitespace().collect();
        if fields.first() == Some(&"plan") {
            current = Some(start(&fields)?);
            continue;
        }
        let replay = current.as_mut().ok_or("missing plan")?;
        let status = if fields == ["restart"] {
            *replay = replay.restart()?;
            "restart"
        } else {
            replay.apply(event(&fields)?).unwrap_or("reject")
        };
        let s = replay.state();
        let order = s.order.map_or("none".to_owned(), |g| format!("{g:?}"));
        let row = format!(
            "{status} {} {:?} {} {} {} {} {} {order} {:?} {} {} {} {} {} {:?} {} {} {} {} {} {} {} {} {}",
            s.now,
            s.entry,
            s.bought,
            s.sold,
            s.taken,
            s.deadline,
            s.generation,
            s.phase,
            s.reserved,
            s.covered,
            s.seq,
            s.observed,
            s.high,
            s.signal,
            s.decision,
            s.desired_sale,
            s.gap_since,
            s.gap_ms,
            u8::from(s.breached),
            u8::from(s.freeze_and_reconcile),
            s.position(),
            s.position() - s.covered,
            u8::from(s.closed())
        );
        println!("{}", row.to_ascii_lowercase());
    }
    Ok(())
}
