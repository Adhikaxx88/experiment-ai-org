//! Offline playbook metadata eligibility, not authorization or a policy write.
#![forbid(unsafe_code)]

use std::num::NonZeroU64;

/// Opaque ID from a trusted registry, with a bounded canonical ASCII spelling.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Id<'a>(&'a str);

impl<'a> Id<'a> {
    pub fn parse(value: &'a str) -> Option<Self> {
        (!value.is_empty()
            && value.len() <= 64
            && value
                .bytes()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-')
            && !value.starts_with('-')
            && !value.ends_with('-'))
        .then_some(Self(value))
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Scope<'a> {
    pub project: Id<'a>,
    pub domain: Id<'a>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Revision<'a> {
    pub scope: Scope<'a>,
    pub playbook: Id<'a>,
    pub revision: NonZeroU64,
}

/// Only a read-only advisory artifact is in scope. Unknown classification is not advisory.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Safety {
    ReadOnlyAdvisory,
    EffectfulOrPrivileged,
    Unknown,
}

/// Inputs must come from authoritative, authenticated stores under a consistent snapshot.
/// Changing content or safety classification requires a new immutable revision.
pub struct Candidate<'a> {
    pub edition: Revision<'a>,
    pub safety: Safety,
    pub evaluation: Id<'a>,
    pub expires_at: NonZeroU64,
    pub revoked: bool,
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Outcome {
    PassedRequiredChecks,
    Failed,
    Inconclusive,
}

/// Authenticated outcome, never a model-reported confidence score.
pub struct Proof<'a> {
    pub edition: Revision<'a>,
    pub id: Id<'a>,
    pub outcome: Outcome,
    pub expires_at: NonZeroU64,
    pub revoked: bool,
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Verdict {
    Approved,
    Pending,
    Rejected,
}

/// Must originate from an authenticated, authorized reviewer for this scope.
pub struct Review<'a> {
    pub edition: Revision<'a>,
    pub evaluation: Id<'a>,
    pub verdict: Verdict,
    pub expires_at: NonZeroU64,
    pub revoked: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Block {
    WrongEdition,
    Unsafe,
    InvalidClock,
    CandidateInactive,
    ProofMissing,
    ProofInvalid,
    ReviewMissing,
    ReviewInvalid,
}

/// Compare a candidate against the trusted current edition, proof and review.
/// `now` is Unix seconds; expiration is exclusive. Success is only eligibility
/// for a read-only playbook, never execution or policy promotion permission.
pub fn eligible(
    current: Revision<'_>,
    candidate: &Candidate<'_>,
    proof: Option<&Proof<'_>>,
    review: Option<&Review<'_>>,
    now: u64,
) -> Result<(), Block> {
    if now == 0 {
        return Err(Block::InvalidClock);
    }
    if candidate.edition != current {
        return Err(Block::WrongEdition);
    }
    if candidate.safety != Safety::ReadOnlyAdvisory {
        return Err(Block::Unsafe);
    }
    if candidate.revoked || now >= candidate.expires_at.get() {
        return Err(Block::CandidateInactive);
    }
    let proof = proof.ok_or(Block::ProofMissing)?;
    if proof.edition != current
        || proof.id != candidate.evaluation
        || proof.outcome != Outcome::PassedRequiredChecks
        || proof.revoked
        || now >= proof.expires_at.get()
    {
        return Err(Block::ProofInvalid);
    }
    let review = review.ok_or(Block::ReviewMissing)?;
    if review.edition != current
        || review.evaluation != proof.id
        || review.verdict != Verdict::Approved
        || review.revoked
        || now >= review.expires_at.get()
    {
        return Err(Block::ReviewInvalid);
    }
    Ok(())
}
