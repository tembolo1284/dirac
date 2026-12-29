use dirac_strategy::exit::{Event, ExitPolicy, Group, Input, Replay, Report, Signal, SpotPlan};

fn plan() -> SpotPlan {
    SpotPlan {
        lots: 100,
        limit_ticks: 1000,
        created_ms: 100,
        exit: ExitPolicy {
            stop_ticks: 50,
            target_ticks: 100,
            take_lots: 10,
            trail_ticks: 40,
            thesis_bid_ticks: 970,
            hold_ms: 1000,
            max_age_ms: 5,
            max_gap_ms: 10,
        },
    }
}

fn event(id: u64, input: Input) -> Event {
    Event {
        id,
        now: 100 + id,
        input,
    }
}

fn bid(id: u64, ticks: u64) -> Event {
    event(
        id,
        Input::Bid {
            sequence: id,
            observed_ms: 100 + id,
            ticks,
            synchronized: true,
        },
    )
}

fn group(generation: u64, group: Group, lots: u64) -> Input {
    Input::Reserve {
        generation,
        group,
        lots,
    }
}

#[test]
fn invalid_policies_fail_before_replay() {
    let p = plan();
    for exit in [
        ExitPolicy {
            hold_ms: 0,
            ..p.exit
        },
        ExitPolicy {
            stop_ticks: 0,
            ..p.exit
        },
        ExitPolicy {
            target_ticks: 0,
            ..p.exit
        },
        ExitPolicy {
            thesis_bid_ticks: 950,
            ..p.exit
        },
        ExitPolicy {
            take_lots: 0,
            ..p.exit
        },
        ExitPolicy {
            max_gap_ms: 0,
            ..p.exit
        },
        ExitPolicy {
            trail_ticks: u64::MAX,
            ..p.exit
        },
    ] {
        assert!(Replay::new(SpotPlan { exit, ..p }).is_err());
    }
}

#[test]
fn acceptance_replays_inventory_siblings_and_high_water() {
    let mut r = Replay::new(plan()).unwrap();
    for e in [
        event(1, Input::Buy(40)),
        event(2, Input::CancelEntry),
        event(3, Input::EntryDone(60)),
        event(4, group(1, Group::Linked, 40)),
    ] {
        r.apply(e).unwrap();
    }
    r = r.restart().unwrap();
    assert_eq!(r.state().covered, 0);
    r.apply(event(5, Input::Update(1, Report::Ack(40))))
        .unwrap();
    r.apply(bid(6, 1100)).unwrap();
    assert_eq!(r.state().desired_sale, 10);
    let fill = event(7, Input::Update(1, Report::Take(10)));
    r.apply(fill).unwrap();
    r = r.restart().unwrap();
    assert_eq!(r.apply(fill), Ok("duplicate"));
    let s = *r.state();
    assert_eq!((s.position(), s.reserved, s.covered), (30, 30, 0));
    assert!(s.freeze_and_reconcile);
    assert!(r.apply(event(8, group(2, Group::Stop, 30))).is_err());
    assert_eq!(*r.state(), s);
    r.apply(event(9, Input::Update(1, Report::Reconfirm(30))))
        .unwrap();
    assert_eq!((r.state().covered, r.state().gap_ms), (30, 6));
    assert!(!r.state().freeze_and_reconcile);
    r.apply(bid(10, 1200)).unwrap();
    r = r.restart().unwrap();
    r.apply(bid(11, 1160)).unwrap();
    assert_eq!((r.state().signal, r.state().decision), (Signal::Trail, 11));
    r.apply(event(12, Input::Update(1, Report::Stopped(30))))
        .unwrap();
    assert!(!r.state().closed());
    r.apply(event(13, Input::Update(1, Report::Clear))).unwrap();
    assert!(r.state().closed());
}

#[test]
fn gap_deadline_latches_even_if_ack_arrives_at_boundary() {
    let mut r = Replay::new(plan()).unwrap();
    r.apply(event(1, Input::Buy(100))).unwrap();
    r.apply(event(2, group(1, Group::Stop, 100))).unwrap();
    r.apply(event(11, Input::Update(1, Report::Ack(100))))
        .unwrap();
    let s = r.state();
    assert_eq!((s.gap_ms, s.gap_since, s.covered), (10, 0, 100));
    assert!(s.breached && s.freeze_and_reconcile);
}

#[test]
fn reject_invalid_event_without_consuming_identity_or_time() {
    let mut r = Replay::new(plan()).unwrap();
    r.apply(event(1, Input::Buy(40))).unwrap();
    let state = *r.state();
    for e in [
        event(1, Input::Buy(20)),
        event(2, Input::Buy(61)),
        event(2, group(1, Group::Unlinked, 40)),
        event(2, group(1, Group::Stop, 41)),
        event(2, Input::Update(1, Report::Clear)),
        bid(2, u64::MAX),
    ] {
        assert!(r.apply(e).is_err());
        assert_eq!(*r.state(), state);
    }
    r.apply(bid(2, 950)).unwrap();
    assert_eq!(r.state().signal, Signal::Stop);
}
