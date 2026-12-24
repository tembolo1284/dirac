use std::collections::BTreeMap;

use dirac_paper_proposal::day::DayProposal;
use dirac_paper_proposal::freshness::check_replay;

use pauli_core::NewOrder;
use pauli_core::codec::encode;
use pauli_core::instrument::InstrumentSpec;
use pauli_core::replay::{RecordAction, ReplayRecord};
use pauli_core::venue::ExecutionScope;

use sha2::{Digest, Sha256};

use crate::{ExecutionIds, IntakeError, Mapping, ReplayClock, dependency};

const DOMAIN: &str = "dirac-planck-paper-intent-v1";

/// Immutable paper request.
///
/// This is not pauli_intent's Coinbase OrderIntent.
#[derive(Debug, Clone)]
pub struct PlanckPaperIntent {
    proposal: DayProposal,
    mapping: Mapping,
    order: NewOrder,
    record: BTreeMap<String, String>,
    fingerprint: String,
}

fn put(hash: &mut Sha256, text: &str) {
    hash.update((text.len() as u64).to_be_bytes());
    hash.update(text.as_bytes());
}

impl PlanckPaperIntent {
    pub(crate) fn new(
        proposal: DayProposal,
        mapping: Mapping,
        ids: ExecutionIds,
        order: NewOrder,
        artifact: &str,
    ) -> Result<Self, IntakeError> {
        let order_record = encode(&ReplayRecord::new(1, RecordAction::Register(order.clone())))
            .map_err(dependency)?;

        let spec = &mapping.instrument;
        let context = proposal.context();

        let record: BTreeMap<String, String> = [
            ("schema", DOMAIN.to_owned()),
            ("proposal_id", context.proposal_id.clone()),
            ("model_version", context.strategy_id.clone()),
            (
                "artifact_sha256",
                format!("{:x}", Sha256::digest(artifact.as_bytes())),
            ),
            ("run_id", proposal.run().run_id.clone()),
            (
                "source_sequence",
                proposal.input().quote.sequence().to_string(),
            ),
            ("created_at_ns", context.created_at_ns.to_string()),
            ("valid_until_ns", context.valid_until_ns.to_string()),
            ("venue", "planck".into()),
            ("environment", "paper".into()),
            ("instance_id", mapping.scope.instance_id().into()),
            ("account_id", mapping.scope.account_id().into()),
            ("portfolio_id", mapping.scope.portfolio_id().into()),
            ("leg_id", ids.leg_id.to_string()),
            ("spec_version", mapping.spec_version.to_string()),
            ("symbol_id", mapping.symbol_id.to_string()),
            ("instrument_id", spec.id().to_string()),
            ("destination_symbol", spec.destination_symbol().into()),
            (
                "quantity_atoms",
                spec.quantity_increment().atoms().to_string(),
            ),
            (
                "quantity_scale",
                spec.quantity_increment().scale().to_string(),
            ),
            ("price_atoms", spec.price_increment().atoms().to_string()),
            ("price_scale", spec.price_increment().scale().to_string()),
            ("minimum_lots", spec.minimum_quantity().lots().to_string()),
            ("post_only", "false".into()),
            ("order_record", order_record),
        ]
        .into_iter()
        .map(|(key, value)| (key.to_owned(), value))
        .collect();

        let mut hash = Sha256::new();

        hash.update(DOMAIN.as_bytes());
        hash.update(b"\n");

        for (key, value) in &record {
            put(&mut hash, key);
            put(&mut hash, value);
        }

        let fingerprint = format!("{:x}", hash.finalize());

        Ok(Self {
            proposal,
            mapping,
            order,
            record,
            fingerprint,
        })
    }

    pub fn proposal(&self) -> &DayProposal {
        &self.proposal
    }

    pub fn order(&self) -> &NewOrder {
        &self.order
    }

    pub fn instrument(&self) -> &InstrumentSpec {
        &self.mapping.instrument
    }

    pub fn scope(&self) -> &ExecutionScope {
        &self.mapping.scope
    }

    pub fn fingerprint(&self) -> &str {
        &self.fingerprint
    }

    pub fn record(&self) -> &BTreeMap<String, String> {
        &self.record
    }

    pub fn post_only(&self) -> bool {
        false
    }

    /// Recheck at a later recorded time.
    ///
    /// This is not a risk or live admission check.
    pub fn check_replay_at(&self, clock: ReplayClock) -> Result<(), IntakeError> {
        check_replay(&self.proposal, clock.now_ns, clock.max_input_age_ns)
            .map_err(IntakeError::Freshness)
    }

    /// Evidence only.
    ///
    /// There is deliberately no executable JSON importer.
    pub fn to_json(&self) -> Result<String, IntakeError> {
        let value = serde_json::json!({
            "schema": "dirac-planck-intake-evidence-v1",
            "fingerprint": self.fingerprint,
            "record": self.record,
            "risk_approval": false,
            "execution_authorized": false
        });

        Ok(serde_json::to_string_pretty(&value).map_err(dependency)? + "\n")
    }
}
