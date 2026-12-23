use dirac_intent::proposal::ProposalContext;

use crate::{PaperProposal, RecordedQuote, RunScope, SourceMetadata, StrategyConfig};

/// A reproduced DAY proposal.
///
/// Construction is confined to the v2 decoder.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DayProposal {
    basis: PaperProposal,
    context: ProposalContext,
}

impl DayProposal {
    pub(super) fn new(basis: PaperProposal, id: String) -> Self {
        let mut context = basis.context().clone();

        context.proposal_id = id;
        context.strategy_id = super::MODEL.into();

        Self { basis, context }
    }

    pub fn context(&self) -> &ProposalContext {
        &self.context
    }

    pub fn run(&self) -> &RunScope {
        self.basis.run()
    }

    pub fn source(&self) -> &SourceMetadata {
        self.basis.source()
    }

    pub fn input(&self) -> RecordedQuote {
        self.basis.input()
    }

    pub fn config(&self) -> StrategyConfig {
        self.basis.config()
    }

    pub fn quantity_lots(&self) -> u64 {
        self.basis.quantity_lots()
    }

    pub fn limit_price_ticks(&self) -> i64 {
        self.basis.limit_price_ticks()
    }

    pub fn environment(&self) -> &'static str {
        "paper"
    }

    pub fn execution_venue(&self) -> &'static str {
        "planck"
    }

    pub fn side(&self) -> &'static str {
        "buy"
    }

    pub fn instruction(&self) -> &'static str {
        super::INSTRUCTION
    }

    pub fn post_only(&self) -> bool {
        false
    }
}
