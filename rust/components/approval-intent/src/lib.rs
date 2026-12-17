//! Pure comparison of trusted purchase facts. Never an authorization token.
//! The broker must authenticate both sources and serialize consumption itself.
#![forbid(unsafe_code)]

/// Immutable facts from the original decision or the current broker transaction.
/// The complete, canonical payload covers fields not modeled separately here.
#[derive(Clone, Copy, PartialEq, Eq)]
pub struct Purchase<'a> {
    pub tenant: &'a str,
    pub project: &'a str,
    pub run: &'a str,
    pub action_id: &'a str,
    pub agent: &'a str,
    pub approver: &'a str,
    pub tool: &'a str,
    pub operation: &'a str,
    pub recipient: &'a str,
    pub usd_cents: u64,
    pub canonical_payload: &'a [u8],
    pub policy_revision: u64,
    pub registry_revision: u64,
    pub approval_revision: u64,
}

impl Purchase<'_> {
    fn complete(&self) -> bool {
        [
            self.tenant,
            self.project,
            self.run,
            self.action_id,
            self.agent,
            self.approver,
            self.tool,
            self.operation,
            self.recipient,
        ]
        .iter()
        .all(|s| !s.is_empty() && s.trim() == *s && !s.chars().any(char::is_control))
            && self.agent != self.approver
            && self.usd_cents > 0
            && self.policy_revision > 0
            && self.registry_revision > 0
            && self.approval_revision > 0
            && !self.canonical_payload.iter().all(u8::is_ascii_whitespace)
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Status {
    Pending,
    Approved,
    Denied,
    Revoked,
    Expired,
    Unknown,
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Execution {
    NotStarted,
    Started,
    Completed,
    Unknown,
}

/// Snapshot loaded under lock from the broker's authenticated approval store.
/// Times are Unix seconds. Never accept this data structure over the wire.
#[derive(Clone, Copy)]
pub struct Record<'a> {
    pub purchase: Purchase<'a>,
    pub status: Status,
    pub approved_at: u64,
    pub expires_at: u64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Mismatch {
    Missing,
    NotApproved,
    InvalidTime,
    Incomplete,
    Changed,
    AlreadyStarted,
    Reconcile,
}

/// Compare inside the broker transaction. Ok(()) does NOT authorize dispatch.
pub fn compare(
    record: Option<&Record<'_>>,
    current: &Purchase<'_>,
    execution: Execution,
    now: u64,
) -> Result<(), Mismatch> {
    match execution {
        Execution::Unknown => return Err(Mismatch::Reconcile),
        Execution::Started | Execution::Completed => return Err(Mismatch::AlreadyStarted),
        Execution::NotStarted => {}
    }
    let record = record.ok_or(Mismatch::Missing)?;
    if record.status != Status::Approved {
        return Err(Mismatch::NotApproved);
    }
    if record.approved_at == 0 || now < record.approved_at || now >= record.expires_at {
        return Err(Mismatch::InvalidTime);
    }
    if !record.purchase.complete() || !current.complete() {
        return Err(Mismatch::Incomplete);
    }
    if record.purchase != *current {
        return Err(Mismatch::Changed);
    }
    Ok(())
}
