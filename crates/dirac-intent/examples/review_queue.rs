use std::error::Error;

use dirac_core::Quote;
use dirac_intent::proposal::{BasisSnapshot, ProposalContext, build_basis_proposal};
use dirac_intent::registry::ReviewRegistry;
use dirac_intent::validation::ReviewPolicy;
use dirac_rv::basis::{BasisConfig, CarryCosts, YEAR_NS};
use dirac_rv::instrument::{InstrumentKind, InstrumentSpec};
use dirac_rv::market::MarketQuote;

fn main() -> Result<(), Box<dyn Error>> {
    let now_ns = 1_000_000;

    let spot = InstrumentSpec {
        id: "SYNTH-SPOT".into(),
        base_asset: "BTC".into(),
        quote_asset: "USD".into(),
        base_atoms_per_unit: 100,
        quote_atoms_per_unit: 100,
        base_atoms_per_lot: 1,
        price_tick_quote_atoms: 1,
        kind: InstrumentKind::Spot,
    };

    let future = InstrumentSpec {
        id: "SYNTH-FUTURE".into(),
        base_atoms_per_lot: 10,
        kind: InstrumentKind::LinearDatedFuture {
            expiry_ns: now_ns + YEAR_NS,
        },
        ..spot.clone()
    };

    let snapshot = BasisSnapshot {
        spot_market: MarketQuote {
            instrument_id: spot.id.clone(),
            quote: Quote::new(1, now_ns, 9_999, 10_000, 100, 100)?,
            synchronized: true,
        },
        futures_market: MarketQuote {
            instrument_id: future.id.clone(),
            quote: Quote::new(1, now_ns, 10_200, 10_201, 10, 10)?,
            synchronized: true,
        },
        spot,
        future,
        config: BasisConfig {
            futures_contracts: 1,
            now_ns,
            max_quote_age_ns: 10_000,
            max_quote_skew_ns: 1_000,
            min_remaining_ns: 1_000,
            min_net_profit_quote_atoms: 1,
        },
        costs: CarryCosts {
            financing: 10,
            ..CarryCosts::default()
        },
    };

    let context = ProposalContext {
        proposal_id: "demo-basis-0001".into(),
        strategy_id: "dated-basis-v1".into(),
        account_scope: "offline-demo-account".into(),
        created_at_ns: now_ns,
        valid_until_ns: now_ns + 5_000,
    };

    let proposal = build_basis_proposal(context, snapshot)?;

    println!("proposal: {}", proposal.context.proposal_id);
    println!(
        "matched quantities: spot={} futures={}",
        proposal.candidate.metrics.spot_lots, proposal.candidate.metrics.futures_contracts,
    );
    println!(
        "estimated net: {} quote atoms",
        proposal.candidate.metrics.estimated_net_quote_atoms,
    );

    let mut registry = ReviewRegistry::new(16)?;

    println!(
        "first registration: {:?}",
        registry.register(proposal.clone())?
    );
    println!("duplicate registration: {:?}", registry.register(proposal)?);

    let policy = ReviewPolicy {
        account_scope: "offline-demo-account",
        now_ns: now_ns + 100,
        max_proposal_age_ns: 1_000,
    };

    registry.reserve("demo-basis-0001", policy)?;
    registry.begin_review("demo-basis-0001", policy)?;

    println!(
        "review state: {:?}",
        registry
            .get("demo-basis-0001")
            .ok_or("missing proposal")?
            .state,
    );

    registry.close("demo-basis-0001")?;

    println!("offline review finished; no approval or order was issued");

    Ok(())
}
