#![recursion_limit = "256"]
//! Reproducible synthetic exit reviews. No approval or order conversion.

use dirac_strategy::exit::{Entry, Event, Group, Input, Phase, Replay, SCHEMA, Signal, SpotPlan};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

pub const FORMAT: &str = "dirac-paper-exit-review-v1";
pub const STRATEGY: &str = "e79f2c7b0b6565bc8187c88025f0f6a369cb1e542fbac00ea3d5f071bcf5c6cb";

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Profile {
    DayLimitOnly,
    SyntheticLinked,
}

#[derive(Clone, Copy)]
pub struct Scope<'a> {
    pub run: &'a str,
    pub account: &'a str,
    pub package: &'a str,
    pub version: u32,
}

fn digest(mut value: Value) -> String {
    value.sort_all_objects();
    format!("{:x}", Sha256::digest(value.to_string().as_bytes()))
}

pub struct Review {
    engine: Replay,
    binding: Value,
    plan_id: String,
    last: u64,
    decision: Value,
}

impl Review {
    pub fn new(scope: Scope<'_>, plan: SpotPlan, profile: Profile) -> Result<Self, &'static str> {
        let engine = Replay::new(plan)?;
        let p = plan.exit;

        if profile != Profile::SyntheticLinked
            || p.stop_ticks == 0
            || p.take_lots == 0
            || p.take_lots >= plan.lots
            || p.trail_ticks == 0
        {
            return Err("requires synthetic linked partial protection");
        }

        if scope.version == 0
            || [scope.run, scope.account, scope.package].iter().any(|s| {
                s.is_empty()
                    || s.len() > 64
                    || !s
                        .bytes()
                        .all(|c| c.is_ascii_alphanumeric() || b"_-".contains(&c))
            })
        {
            return Err("invalid paper scope");
        }

        let policy = json!({
            "schema":SCHEMA,
            "source":"synchronized_spot_bid",
            "owner":"dirac",
            "reference":"entry_limit",
            "activation":"first_fill",
            "priority":["stop","trail","thesis","time","target"],
            "fallback":"freeze_and_reconcile",
            "siblings":"atomic_cap_only",
            "stop_ticks":p.stop_ticks,
            "target_ticks":p.target_ticks,
            "take_lots":p.take_lots,
            "trail_ticks":p.trail_ticks,
            "thesis_bid_ticks":p.thesis_bid_ticks,
            "hold_ms":p.hold_ms,
            "max_age_ms":p.max_age_ms,
            "max_gap_ms":p.max_gap_ms
        });

        let binding = json!({
            "environment":"paper",
            "venue":"synthetic-linked-v1",
            "run_id":scope.run,
            "account_id":scope.account,
            "package_id":scope.package,
            "plan_version":scope.version,
            "strategy_revision":STRATEGY,
            "instrument":"SYN-USD:spot",
            "metadata":"synthetic-v1",
            "risk_policy":"fixture-only-v1",
            "base_fee_lots":0,
            "other_allocations_lots":0,
            "entry":{
                "side":"long",
                "lots":plan.lots,
                "limit_ticks":plan.limit_ticks,
                "created_ms":plan.created_ms
            },
            "exit":policy
        });

        let plan_id = digest(json!([FORMAT, "plan", binding]));

        Ok(Self {
            engine,
            binding,
            plan_id,
            last: 0,
            decision: Value::Null,
        })
    }

    pub fn apply(&mut self, e: Event) -> Result<&'static str, &'static str> {
        let status = self.engine.apply(e)?;

        if status == "duplicate" {
            return Ok(status);
        }

        self.last = e.id;
        let s = self.engine.state();

        if s.decision == 0 {
            self.decision = Value::Null;
        } else if s.decision == e.id {
            let reason = match s.signal {
                Signal::Target => "target",
                Signal::Trail => "trail",
                Signal::Time => "time",
                Signal::Thesis => "thesis",
                Signal::Stop => "stop",
                Signal::None => unreachable!(),
            };

            let bid = match e.input {
                Input::Bid {
                    sequence,
                    observed_ms,
                    ticks,
                    synchronized,
                } => {
                    json!([sequence, observed_ms, ticks, synchronized])
                }
                _ => Value::Null,
            };

            let trigger = json!({
                "event_id":e.id,
                "now_ms":e.now,
                "reason":reason,
                "bid":bid,
                "initial_lots":s.desired_sale
            });

            let id = digest(json!([FORMAT, "decision", self.plan_id, trigger]));

            self.decision = json!({
                "id":id,
                "trigger":trigger
            });
        }

        Ok(status)
    }

    pub fn document(&self) -> String {
        let s = self.engine.state();
        let open = s.position();

        let phase = match s.phase {
            Phase::None => "none",
            Phase::Pending => "pending",
            Phase::Working => "working",
            Phase::Canceling => "canceling",
            Phase::Unknown => "unknown",
        };

        let group = match s.order {
            None => "none",
            Some(Group::Linked) => "linked",
            Some(Group::Stop) => "stop",
            Some(Group::Profit) => "profit",
            Some(Group::Reduce) => "reduce",
            Some(Group::Unlinked) => unreachable!(),
        };

        let entry = match s.entry {
            Entry::Working => "working",
            Entry::Canceling => "canceling",
            Entry::Done => "done",
        };

        let inventory = json!({
            "bought":s.bought,
            "sold":s.sold,
            "open":open,
            "reserved":s.reserved,
            "unreserved":open-s.reserved,
            "protected":s.covered,
            "shortfall":open-s.covered,
            "desired_sale":s.desired_sale,
            "desired_remaining":open-s.desired_sale
        });

        let mut doc = json!({
            "schema":FORMAT,
            "execution_authorized":false,
            "plan_id":self.plan_id,
            "binding":self.binding,
            "decision":self.decision,
            "inventory":inventory,
            "event_id":self.last,
            "now_ms":s.now,
            "deadline_ms":s.deadline,
            "entry_state":entry,
            "generation":s.generation,
            "group":group,
            "phase":phase,
            "high_ticks":s.high,
            "feed_sequence":s.seq,
            "gap_since_ms":s.gap_since,
            "gap_ms":s.gap_ms,
            "breached":s.breached,
            "freeze":s.freeze_and_reconcile,
            "closed":s.closed()
        });

        doc.sort_all_objects();
        doc.to_string()
    }

    /// Compare to independently supplied local scope, plan and replay evidence.
    pub fn verify(&self, offered: &[u8]) -> Result<(), &'static str> {
        if offered != self.document().as_bytes() {
            return Err("paper review mismatch");
        }
        Ok(())
    }
}

pub mod journal;
