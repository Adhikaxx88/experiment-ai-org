//! Project trusted verification evidence to a fixed, worker-safe vocabulary.
#![forbid(unsafe_code)]

/// Stable public tags only. The evaluator must not infer these from hidden
/// answers if releasing even a tag would disclose protected information.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum PublicReason {
    ArtifactMismatch,
    InvalidFormat,
    MissingRequiredField,
    PublicRuleFailed,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Blocker {
    PolicyDenied,
    BudgetExhausted,
    SideEffectUnknown,
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub struct Binding {
    pub project: u128,
    pub run: u128,
    pub task: u128,
    /// Nonzero, unique per dispatch across tiers; supplied by the trusted host.
    pub attempt_id: u128,
    pub attempt: u32,
    pub artifact_digest: [u8; 32],
    pub evaluator_digest: [u8; 32],
}

pub enum Verdict<'a> {
    Verified,
    Rejected(&'a [PublicReason]),
    EvaluatorError,
    /// No details may be shared with the worker.
    PrivateFinding,
}

pub struct Evidence<'a> {
    pub binding: Binding,
    pub receipt_id: u128,
    pub verdict: Verdict<'a>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ReviewCause {
    MissingEvidence,
    InvalidEvidence,
    EvaluatorError,
    PrivateFinding,
    RetryLimit,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Decision {
    Verified,
    Retry(Vec<PublicReason>),
    Review(ReviewCause),
    Blocked(Blocker),
}

/// One initial attempt + one repair within a caller-managed tier. The caller
/// must own and durably enforce the slot, and must recheck all dispatch gates.
pub const MAX_ATTEMPTS: u32 = 2;
pub const MAX_TAGS: usize = 4;

fn bound(v: Binding) -> bool {
    v.project != 0
        && v.run != 0
        && v.task != 0
        && v.attempt_id != 0
        && v.attempt != 0
        && v.artifact_digest != [0; 32]
        && v.evaluator_digest != [0; 32]
}

/// The host authenticates and looks up the receipt before calling this
/// function, and must not expose this input to the worker. Matching opaque
/// identifiers is not authentication. Returns no artifact, receipt or digest.
pub fn decide(
    expected: Binding,
    blocker: Option<Blocker>,
    evidence: Option<Evidence<'_>>,
) -> Decision {
    if let Some(reason) = blocker {
        return Decision::Blocked(reason);
    }
    if !bound(expected) || expected.attempt > MAX_ATTEMPTS {
        return Decision::Review(ReviewCause::InvalidEvidence);
    }
    let Some(evidence) = evidence else {
        return Decision::Review(ReviewCause::MissingEvidence);
    };
    if evidence.binding != expected || evidence.receipt_id == 0 {
        return Decision::Review(ReviewCause::InvalidEvidence);
    }
    match evidence.verdict {
        Verdict::Verified => Decision::Verified,
        Verdict::EvaluatorError => Decision::Review(ReviewCause::EvaluatorError),
        Verdict::PrivateFinding => Decision::Review(ReviewCause::PrivateFinding),
        Verdict::Rejected(tags) => {
            if tags.is_empty() || tags.len() > MAX_TAGS {
                return Decision::Review(ReviewCause::InvalidEvidence);
            }
            if expected.attempt == MAX_ATTEMPTS {
                return Decision::Review(ReviewCause::RetryLimit);
            }
            let mut reasons = tags.to_vec();
            reasons.sort_unstable();
            reasons.dedup();
            Decision::Retry(reasons)
        }
    }
}
