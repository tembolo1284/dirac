use dirac_paper_exit::{Profile, Review, Scope};
use dirac_strategy::exit::{Event, ExitPolicy, Group, Input, Report, SpotPlan};

const T: u64 = 1_704_067_200_000;

const SCOPE: Scope<'static> = Scope {
    run: "paper-10c1",
    account: "synthetic-001",
    package: "partial-001",
    version: 1,
};

const PLAN: SpotPlan = SpotPlan {
    lots: 100,
    limit_ticks: 1000,
    created_ms: T,
    exit: ExitPolicy {
        stop_ticks: 50,
        target_ticks: 100,
        take_lots: 10,
        trail_ticks: 40,
        thesis_bid_ticks: 970,
        hold_ms: 7200000,
        max_age_ms: 5,
        max_gap_ms: 10,
    },
};

fn review() -> Review {
    Review::new(SCOPE, PLAN, Profile::SyntheticLinked).unwrap()
}

fn event(id: u64, ms: u64, input: Input) -> Event {
    Event {
        id,
        now: T + ms,
        input,
    }
}

fn events() -> [Event; 14] {
    use Input::{Buy, CancelEntry, EntryDone, Reserve, Update};

    let bid = |sequence: u64, ms: u64, ticks: u64| Input::Bid {
        sequence,
        observed_ms: T + ms,
        ticks,
        synchronized: true,
    };

    [
        event(1, 0, Buy(40)),
        event(2, 1, CancelEntry),
        event(3, 2, EntryDone(60)),
        event(
            4,
            3,
            Reserve {
                generation: 1,
                group: Group::Linked,
                lots: 40,
            },
        ),
        event(6, 4, Update(1, Report::Ack(40))),
        event(7, 5, bid(1, 5, 1100)),
        event(8, 6, Update(1, Report::Take(10))),
        event(10, 8, Update(1, Report::Clear)),
        event(
            11,
            9,
            Reserve {
                generation: 2,
                group: Group::Stop,
                lots: 30,
            },
        ),
        event(12, 10, Update(2, Report::Ack(30))),
        event(13, 11, bid(2, 11, 1160)),
        event(14, 12, bid(3, 12, 1120)),
        event(15, 13, Update(2, Report::Stopped(30))),
        event(16, 14, Update(2, Report::Clear)),
    ]
}

fn main() {
    let args: Vec<_> = std::env::args().skip(1).collect();

    if !args.is_empty() {
        let [flag, dir, pin, rest @ ..] = args.as_slice() else {
            panic!("journal arguments")
        };

        assert_eq!(flag, "--journal");

        let j = dirac_paper_exit::journal::Journal {
            dir: std::path::Path::new(dir),
            scope: SCOPE,
            plan: PLAN,
            profile: Profile::SyntheticLinked,
        };

        let result = match (pin.as_str(), rest) {
            ("init", []) => j.create(),
            (_, []) => j.step(pin, None),
            (_, [cmd]) => j.step(pin, Some(cmd)),
            _ => panic!("journal arguments"),
        };

        match result {
            Ok(s) => println!("{} {}\n{}", s.status, s.tip, s.document),
            Err(e) => {
                eprintln!("{e}");
                std::process::exit(2);
            }
        }

        return;
    }
    let mut r = review();
    println!("{}", r.document());

    for e in events() {
        assert_eq!(r.apply(e), Ok("ok"));
        println!("{}", r.document());
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reject_unsupported_before_entry() {
        assert!(Review::new(SCOPE, PLAN, Profile::DayLimitOnly).is_err());

        let mut bad = PLAN;
        bad.exit.take_lots = 0;

        assert!(Review::new(SCOPE, bad, Profile::SyntheticLinked).is_err());

        assert!(
            Review::new(
                Scope {
                    version: 0,
                    ..SCOPE
                },
                PLAN,
                Profile::SyntheticLinked
            )
            .is_err()
        );
    }

    #[test]
    fn independent_scope_and_policy() {
        let doc = review().document();

        for scope in [
            Scope {
                run: "other",
                ..SCOPE
            },
            Scope {
                account: "other",
                ..SCOPE
            },
            Scope {
                package: "other",
                ..SCOPE
            },
            Scope {
                version: 2,
                ..SCOPE
            },
        ] {
            let other = Review::new(scope, PLAN, Profile::SyntheticLinked).unwrap();

            assert!(other.verify(doc.as_bytes()).is_err());
        }

        let mut other = PLAN;
        other.exit.trail_ticks += 1;

        assert!(
            Review::new(SCOPE, other, Profile::SyntheticLinked)
                .unwrap()
                .verify(doc.as_bytes())
                .is_err()
        );
    }

    #[test]
    fn reproduce_every_prefix_and_reject_mutations() {
        let mut original = review();
        let mut prefix = Vec::new();

        for e in events() {
            let stale = original.document();
            original.apply(e).unwrap();
            prefix.push(e);

            let mut copy = review();

            for item in &prefix {
                copy.apply(*item).unwrap();
            }

            let doc = original.document();

            copy.verify(doc.as_bytes()).unwrap();

            assert!(copy.verify(stale.as_bytes()).is_err());

            assert!(
                copy.verify(doc.replace("false", "true").as_bytes())
                    .is_err()
            );

            assert!(copy.verify(format!("{doc} ").as_bytes()).is_err());

            assert_eq!(copy.apply(e), Ok("duplicate"));

            copy.verify(doc.as_bytes()).unwrap();
        }
    }

    #[test]
    fn conflict_and_oversell_preserve_state() {
        let mut r = review();

        for e in &events()[..7] {
            r.apply(*e).unwrap();
        }

        let after = r.document();

        assert!(
            r.apply(event(8, 6, Input::Update(1, Report::Take(1))))
                .is_err()
        );

        assert!(
            r.apply(event(
                9,
                7,
                Input::Reserve {
                    generation: 2,
                    group: Group::Stop,
                    lots: 30
                }
            ))
            .is_err()
        );

        r.verify(after.as_bytes()).unwrap();
    }

    #[test]
    fn same_decision_after_partial_execution() {
        let mut r = review();

        for e in &events()[..6] {
            r.apply(*e).unwrap();
        }

        let parse = |r: &Review| serde_json::from_str::<serde_json::Value>(&r.document()).unwrap();

        let before = parse(&r);

        r.apply(event(8, 6, Input::Update(1, Report::Take(4))))
            .unwrap();

        let after = parse(&r);

        assert_eq!(after["decision"], before["decision"]);
        assert_eq!(after["inventory"]["desired_sale"], 6);
        assert_eq!(after["inventory"]["reserved"], 36);
        assert_eq!(after["inventory"]["protected"], 0);
        assert_eq!(after["freeze"].as_bool(), Some(true));
    }
}
