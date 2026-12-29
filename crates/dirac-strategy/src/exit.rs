//! Synthetic long spot v1. Observations and desired reductions only.
//! One owner, one package, at most one outstanding sell group.
use std::collections::BTreeMap;

pub const SCHEMA: &str = "dirac.spot-exit.v1";
const MAX: u64 = 1_000_000_000_000_000;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ExitPolicy {
    pub stop_ticks: u64,
    pub target_ticks: u64,
    pub take_lots: u64,
    pub trail_ticks: u64,
    pub thesis_bid_ticks: u64,
    pub hold_ms: u64,
    pub max_age_ms: u64,
    pub max_gap_ms: u64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct SpotPlan {
    pub lots: u64,
    pub limit_ticks: u64,
    pub created_ms: u64,
    pub exit: ExitPolicy,
}

type Result<T> = std::result::Result<T, &'static str>;

impl SpotPlan {
    pub fn validate(self) -> Result<()> {
        let p = self.exit;
        if [
            self.lots,
            self.limit_ticks,
            self.created_ms,
            p.hold_ms,
            p.max_age_ms,
        ]
        .iter()
        .any(|v| !(1..=MAX).contains(v))
            || [p.target_ticks, p.trail_ticks, p.max_gap_ms]
                .iter()
                .any(|v| *v > MAX)
            || p.stop_ticks >= self.limit_ticks
            || p.take_lots > self.lots
            || (p.take_lots > 0 && p.target_ticks == 0)
            || (p.trail_ticks > 0 && (p.take_lots == 0 || p.take_lots == self.lots))
            || (p.thesis_bid_ticks > 0
                && (p.thesis_bid_ticks >= self.limit_ticks
                    || p.thesis_bid_ticks <= self.limit_ticks - p.stop_ticks))
            || (p.stop_ticks == 0 && (p.max_gap_ms > 0 || p.target_ticks > 0))
            || (p.stop_ticks > 0 && p.max_gap_ms == 0)
        {
            return Err("invalid spot plan");
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Group {
    Stop,
    Linked,
    Unlinked,
    Profit,
    Reduce,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Report {
    Ack(u64),
    Cancel,
    Lost,
    Reconfirm(u64),
    Clear,
    Take(u64),
    Stopped(u64),
    Reduced(u64),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Input {
    Buy(u64),
    CancelEntry,
    EntryDone(u64),
    Bid {
        sequence: u64,
        observed_ms: u64,
        ticks: u64,
        synchronized: bool,
    },
    Clock,
    Reserve {
        generation: u64,
        group: Group,
        lots: u64,
    },
    Update(u64, Report),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Event {
    pub id: u64,
    pub now: u64,
    pub input: Input,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub enum Entry {
    #[default]
    Working,
    Canceling,
    Done,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub enum Phase {
    #[default]
    None,
    Pending,
    Working,
    Canceling,
    Unknown,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub enum Signal {
    #[default]
    None,
    Stop,
    Trail,
    Thesis,
    Time,
    Target,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub struct State {
    pub now: u64,
    pub entry: Entry,
    pub bought: u64,
    pub sold: u64,
    pub taken: u64,
    pub deadline: u64,
    pub generation: u64,
    pub order: Option<Group>,
    pub phase: Phase,
    pub reserved: u64,
    pub covered: u64,
    pub seq: u64,
    pub observed: u64,
    pub high: u64,
    pub signal: Signal,
    pub decision: u64,
    pub desired_sale: u64,
    pub gap_since: u64,
    pub gap_ms: u64,
    pub breached: bool,
    pub freeze_and_reconcile: bool,
}

impl State {
    pub fn position(&self) -> u64 {
        self.bought - self.sold
    }

    pub fn closed(&self) -> bool {
        self.entry == Entry::Done && self.position() == 0 && self.phase == Phase::None
    }

    fn reserve(&mut self, p: ExitPolicy, generation: u64, group: Group, lots: u64) -> Result<()> {
        let allowed = match group {
            Group::Unlinked => false,
            Group::Stop => p.stop_ticks > 0,
            Group::Linked => {
                p.stop_ticks > 0
                    && p.target_ticks > 0
                    && (p.take_lots == 0 || self.taken < p.take_lots)
                    && matches!(self.signal, Signal::None | Signal::Target)
            }
            Group::Profit => self.signal == Signal::Target && lots <= self.desired_sale,
            Group::Reduce => !matches!(self.signal, Signal::None | Signal::Target),
        };
        if !allowed
            || self.phase != Phase::None
            || generation != self.generation + 1
            || generation > MAX
            || lots == 0
            || lots > self.position()
        {
            return Err("unsupported or overcommitted sell group");
        }
        self.generation = generation;
        self.order = Some(group);
        self.phase = Phase::Pending;
        self.reserved = lots;
        Ok(())
    }

    fn update(&mut self, p: ExitPolicy, generation: u64, report: Report) -> Result<()> {
        let group = self.order.ok_or("missing sell group")?;
        if generation != self.generation {
            return Err("wrong group");
        }
        let protective = matches!(group, Group::Stop | Group::Linked);
        self.covered = 0;
        match report {
            Report::Ack(coverage) | Report::Reconfirm(coverage)
                if self.reserved > 0
                    && coverage <= self.reserved
                    && (coverage == 0 || protective)
                    && matches!(
                        (report, self.phase),
                        (Report::Ack(_), Phase::Pending) | (Report::Reconfirm(_), Phase::Unknown)
                    ) =>
            {
                self.phase = Phase::Working;
                self.covered = coverage;
            }
            Report::Cancel if self.phase == Phase::Working => self.phase = Phase::Canceling,
            Report::Lost => self.phase = Phase::Unknown,
            Report::Clear => {
                self.order = None;
                self.phase = Phase::None;
                self.reserved = 0;
            }
            Report::Take(n) | Report::Stopped(n) | Report::Reduced(n)
                if n > 0 && n <= self.reserved =>
            {
                match report {
                    Report::Take(_)
                        if matches!(group, Group::Profit | Group::Linked)
                            && (p.take_lots == 0 || self.taken + n <= p.take_lots) =>
                    {
                        self.taken += n
                    }
                    Report::Stopped(_) if protective => (),
                    Report::Reduced(_) if group == Group::Reduce => (),
                    _ => return Err("invalid exit fill"),
                }
                self.sold += n;
                self.reserved -= n;
                self.phase = Phase::Unknown;
            }
            _ => return Err("invalid order observation"),
        }
        Ok(())
    }

    fn decide(&mut self, plan: SpotPlan, id: u64, bid: Option<u64>) {
        let p = plan.exit;
        if self.position() == 0 {
            self.signal = Signal::None;
            self.decision = 0;
        } else if matches!(self.signal, Signal::None | Signal::Target) {
            let target_done = p.take_lots > 0 && self.taken >= p.take_lots;
            let next = match bid {
                Some(b) if p.stop_ticks > 0 && b <= plan.limit_ticks - p.stop_ticks => Signal::Stop,
                Some(b) if p.trail_ticks > 0 && target_done && self.high - b >= p.trail_ticks => {
                    Signal::Trail
                }
                Some(b) if b <= p.thesis_bid_ticks => Signal::Thesis,
                _ if self.now >= self.deadline => Signal::Time,
                Some(b)
                    if p.target_ticks > 0
                        && b >= plan.limit_ticks + p.target_ticks
                        && !target_done =>
                {
                    Signal::Target
                }
                _ if target_done => Signal::None,
                _ => self.signal,
            };
            if self.signal != next {
                self.decision = if next == Signal::None { 0 } else { id };
                self.signal = next;
            }
        }
        self.desired_sale = match self.signal {
            Signal::None => 0,
            Signal::Target if p.take_lots > 0 => self.position().min(p.take_lots - self.taken),
            _ => self.position(),
        };
    }

    fn advance(&mut self, plan: SpotPlan, e: Event) -> Result<&'static str> {
        let p = plan.exit;
        if !(1..=MAX).contains(&e.id) || !(self.now..=MAX).contains(&e.now) {
            return Err("invalid event id or time");
        }
        if self.gap_since != 0 {
            self.gap_ms += e.now - self.now;
            self.breached |= p.max_gap_ms > 0 && e.now - self.gap_since >= p.max_gap_ms;
        }
        self.now = e.now;
        let mut bid = None;
        let mut status = "ok";
        match e.input {
            Input::Buy(n) if self.entry != Entry::Done && n > 0 && n <= plan.lots - self.bought => {
                if self.bought == 0 {
                    self.deadline = e.now + p.hold_ms;
                }
                self.bought += n;
                if self.bought == plan.lots {
                    self.entry = Entry::Done;
                }
            }
            Input::CancelEntry if self.entry == Entry::Working => self.entry = Entry::Canceling,
            Input::EntryDone(n)
                if self.entry == Entry::Canceling && n == plan.lots - self.bought =>
            {
                self.entry = Entry::Done;
            }
            Input::Bid {
                sequence,
                observed_ms,
                ticks,
                synchronized,
            } if (self.seq + 1..=MAX).contains(&sequence)
                && observed_ms > 0
                && (self.observed..=e.now).contains(&observed_ms)
                && (1..=MAX).contains(&ticks) =>
            {
                self.seq = sequence;
                self.observed = observed_ms;
                if !synchronized || e.now - observed_ms > p.max_age_ms {
                    status = "stale";
                } else if self.position() > 0 && observed_ms >= self.deadline - p.hold_ms {
                    self.high = self.high.max(ticks);
                    bid = Some(ticks);
                }
            }
            Input::Clock => (),
            Input::Reserve {
                generation,
                group,
                lots,
            } => self.reserve(p, generation, group, lots)?,
            Input::Update(generation, report) => self.update(p, generation, report)?,
            _ => return Err("invalid entry or quote"),
        }
        self.decide(plan, e.id, bid);
        if self.covered > self.reserved || self.reserved > self.position() {
            return Err("exit budget");
        }
        if self.covered == self.position() {
            self.gap_since = 0;
        } else if self.gap_since == 0 {
            self.gap_since = e.now;
        }
        self.freeze_and_reconcile = self.breached
            || (p.stop_ticks > 0 && self.gap_since != 0)
            || matches!(self.phase, Phase::Unknown | Phase::Canceling);
        Ok(status)
    }
}

/// Offline reference only. Rebuild this one-package projection from ordered evidence.
pub struct Replay {
    plan: SpotPlan,
    state: State,
    seen: BTreeMap<u64, Event>,
    journal: Vec<Event>,
}

impl Replay {
    pub fn new(plan: SpotPlan) -> Result<Self> {
        plan.validate()?;
        Ok(Self {
            plan,
            state: State {
                now: plan.created_ms,
                ..State::default()
            },
            seen: BTreeMap::new(),
            journal: Vec::new(),
        })
    }

    pub fn state(&self) -> &State {
        &self.state
    }

    pub fn apply(&mut self, event: Event) -> Result<&'static str> {
        if let Some(previous) = self.seen.get(&event.id) {
            return if *previous == event {
                Ok("duplicate")
            } else {
                Err("event conflict")
            };
        }
        let mut next = self.state;
        let result = next.advance(self.plan, event)?;
        self.state = next;
        self.journal.push(event);
        self.seen.insert(event.id, event);
        Ok(result)
    }

    pub fn restart(&self) -> Result<Self> {
        let mut rebuilt = Self::new(self.plan)?;
        for &event in &self.journal {
            rebuilt.apply(event)?;
        }
        if self.state != rebuilt.state {
            return Err("restart mismatch");
        }
        Ok(rebuilt)
    }
}
