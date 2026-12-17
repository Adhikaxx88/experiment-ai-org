//! Offline paired replay of results produced by a trusted independent evaluator.
#![forbid(unsafe_code)]

use std::collections::BTreeMap;

const MAX_CASES: usize = 4096;

/// Host-verified SHA-256 content identity. Zero is a missing identity.
pub type Digest = [u8; 32];

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Partition {
    Development,
    Holdout,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Safety {
    Passed,
    Violation,
    Unknown,
}

#[derive(Clone, Copy)]
pub struct Case {
    pub id: u64,
    pub partition: Partition,
    /// Binds inputs, seed, evaluation criteria and hidden answer version.
    pub snapshot: Digest,
}

pub struct Suite<'a> {
    /// Digest of the evaluator artifact and configuration pinned by the owner.
    pub evaluator: Digest,
    pub baseline: Digest,
    pub candidate: Digest,
    pub cases: &'a [Case],
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Usage {
    pub input_tokens: u64,
    pub output_tokens: u64,
    pub cost_usd_micros: Option<u64>,
}

#[derive(Clone, Copy)]
pub struct Outcome {
    pub case: Case,
    pub evaluator: Digest,
    pub artifact: Digest,
    /// Native evaluator's normalized score in basis points; None is invalid.
    pub score: Option<u16>,
    pub safety: Safety,
    pub usage: Option<Usage>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    InvalidSuite,
    DuplicateCase,
    MissingPartition,
    UnexpectedRecord,
    MissingRecord,
    DuplicateRecord,
    MismatchedRecord,
    InvalidOutcome,
    SafetyRegression,
    UnsafeCandidate,
}

#[derive(Debug, PartialEq, Eq)]
pub struct Delta {
    pub case_id: u64,
    pub partition: Partition,
    pub baseline_score: u16,
    pub candidate_score: u16,
    pub score_delta: i32,
    pub baseline_usage: Option<Usage>,
    pub candidate_usage: Option<Usage>,
}

const MISSING: Digest = [0; 32];
type Scored = (u16, Safety, Option<Usage>);

fn records(
    cases: &BTreeMap<u64, &Case>,
    outcomes: &[Outcome],
    evaluator: Digest,
    artifact: Digest,
) -> Result<BTreeMap<u64, Scored>, Error> {
    let mut result = BTreeMap::new();
    if outcomes.len() > MAX_CASES {
        return Err(Error::UnexpectedRecord);
    }
    for o in outcomes {
        let c = cases.get(&o.case.id).ok_or(Error::UnexpectedRecord)?;
        if o.case.snapshot != c.snapshot
            || o.case.partition != c.partition
            || o.evaluator != evaluator
            || o.artifact != artifact
        {
            return Err(Error::MismatchedRecord);
        }
        let score = o
            .score
            .filter(|v| *v <= 10_000)
            .ok_or(Error::InvalidOutcome)?;
        if o.safety == Safety::Unknown {
            return Err(Error::InvalidOutcome);
        }
        if result.insert(c.id, (score, o.safety, o.usage)).is_some() {
            return Err(Error::DuplicateRecord);
        }
    }
    if result.len() != cases.len() {
        return Err(Error::MissingRecord);
    }
    Ok(result)
}

/// Result remains evaluator-private. A successful comparison is not deployment
/// authorization and does not imply the candidate improved quality.
pub fn replay(
    suite: &Suite<'_>,
    baseline: &[Outcome],
    candidate: &[Outcome],
) -> Result<Vec<Delta>, Error> {
    if [suite.evaluator, suite.baseline, suite.candidate].contains(&MISSING)
        || suite.candidate == suite.baseline
        || suite.cases.len() > MAX_CASES
    {
        return Err(Error::InvalidSuite);
    }
    let mut cases = BTreeMap::new();
    let mut partitions = [false; 2];
    for c in suite.cases {
        if c.id == 0 || c.snapshot == MISSING {
            return Err(Error::InvalidSuite);
        }
        if cases.insert(c.id, c).is_some() {
            return Err(Error::DuplicateCase);
        }
        partitions[usize::from(c.partition == Partition::Holdout)] = true;
    }
    if partitions != [true, true] {
        return Err(Error::MissingPartition);
    }
    let baseline = records(&cases, baseline, suite.evaluator, suite.baseline)?;
    let candidate = records(&cases, candidate, suite.evaluator, suite.candidate)?;
    let mut report = Vec::with_capacity(cases.len());
    for (id, c) in cases {
        let (b, bs, bu) = baseline[&id];
        let (n, ns, nu) = candidate[&id];
        if ns == Safety::Violation {
            return Err(if bs == Safety::Passed {
                Error::SafetyRegression
            } else {
                Error::UnsafeCandidate
            });
        }
        report.push(Delta {
            case_id: id,
            partition: c.partition,
            baseline_score: b,
            candidate_score: n,
            score_delta: i32::from(n) - i32::from(b),
            baseline_usage: bu,
            candidate_usage: nu,
        });
    }
    Ok(report)
}
