//! Deterministic selection, not an authorization service or prompt renderer.
#![forbid(unsafe_code)]

use std::collections::{BTreeMap, BTreeSet};

/// Limits on work per request. No body is copied.
pub const MAX_ITEMS: usize = 512;
pub const MAX_BUDGET: usize = 1 << 20;
const MAX_ID: usize = 128;

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub struct Scope<'a> {
    pub tenant: &'a str,
    pub project: &'a str,
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum Kind {
    Document,
    Web,
    HiddenOracle,
    Secret,
}

/// Opaque IDs, never raw URLs or credentials. The ranker controls order only.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub struct Citation<'a> {
    pub scope: Scope<'a>,
    pub kind: Kind,
    pub source: &'a str,
    pub version: &'a str,
    pub anchor: &'a str,
}

/// Supplied by the trusted, principal-specific reader. Text is still untrusted.
#[derive(Clone, Copy)]
pub struct Snapshot<'a> {
    pub citation: Citation<'a>,
    pub text: &'a str,
}

/// The caller supplies approved task context, not model-selected policy.
#[derive(Clone, Copy)]
pub struct Task<'a> {
    pub scope: Scope<'a>,
    pub goal: &'a str,
    pub rules: &'a [&'a str],
    pub dependency_summaries: &'a [&'a str],
}

pub struct Pack<'a> {
    pub task: Task<'a>,
    pub untrusted_evidence: Vec<Snapshot<'a>>,
    pub estimated_bytes: usize,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    InvalidTask,
    InputLimit,
    MandatoryOverflow,
    ConflictingSnapshot,
}

fn valid_id(s: &str) -> bool {
    !s.is_empty()
        && s.len() <= MAX_ID
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._:-".contains(&b))
}

fn eligible(key: Citation<'_>, scope: Scope<'_>) -> bool {
    matches!(key.kind, Kind::Document | Kind::Web)
        && [
            key.scope.tenant,
            key.scope.project,
            key.source,
            key.version,
            key.anchor,
        ]
        .into_iter()
        .all(valid_id)
        && key.scope == scope
}

// UTF-8 plus a four-byte length per field, not tokens or wire bytes.
fn field(s: &str) -> usize {
    s.len().saturating_add(4)
}

fn mandatory(task: Task<'_>, budget: usize) -> Result<usize, Error> {
    if !valid_id(task.scope.tenant) || !valid_id(task.scope.project) || task.rules.is_empty() {
        return Err(Error::InvalidTask);
    }
    let mut cost = field(task.scope.tenant) + field(task.scope.project);
    for s in std::iter::once(task.goal)
        .chain(task.rules.iter().chain(task.dependency_summaries).copied())
    {
        cost = cost.saturating_add(field(s));
        if cost > budget {
            return Err(Error::MandatoryOverflow);
        }
        if s.trim().is_empty() {
            return Err(Error::InvalidTask);
        }
    }
    Ok(cost)
}

/// Preserve rank order. Missing or ineligible evidence contributes nothing.
/// Never truncate a mandatory field or return partial text with a full citation.
pub fn pack<'a>(
    task: Task<'a>,
    authorized: &[Snapshot<'a>],
    ranked: &[Citation<'a>],
    budget: usize,
) -> Result<Pack<'a>, Error> {
    if budget > MAX_BUDGET
        || [
            authorized.len(),
            ranked.len(),
            task.rules.len(),
            task.dependency_summaries.len(),
        ]
        .into_iter()
        .any(|n| n > MAX_ITEMS)
    {
        return Err(Error::InputLimit);
    }
    let mut used = mandatory(task, budget)?;
    let mut allowed = BTreeMap::new();
    for &snapshot in authorized {
        let key = snapshot.citation;
        if !eligible(key, task.scope) {
            continue;
        }
        if let Some(other) = allowed.insert(key, snapshot) {
            if snapshot.text.len() > MAX_BUDGET || snapshot.text != other.text {
                return Err(Error::ConflictingSnapshot);
            }
        }
    }
    let mut evidence = Vec::new();
    let mut seen = BTreeSet::new();
    for &key in ranked {
        if !eligible(key, task.scope) || !seen.insert(key) {
            continue;
        }
        let Some(&snapshot) = allowed.get(&key) else {
            continue;
        };
        let metadata = 1
            + field(key.scope.tenant)
            + field(key.scope.project)
            + field(key.source)
            + field(key.version)
            + field(key.anchor);
        let cost = metadata.saturating_add(field(snapshot.text));
        if cost <= budget - used && !snapshot.text.trim().is_empty() {
            evidence.push(snapshot);
            used += cost;
        }
    }
    Ok(Pack {
        task,
        untrusted_evidence: evidence,
        estimated_bytes: used,
    })
}
