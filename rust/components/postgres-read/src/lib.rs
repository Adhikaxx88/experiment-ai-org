//! Read-only lookup for Nusa's existing project and run records.
//! A caller must authenticate and authorize tenant/project access first.
#![forbid(unsafe_code)]

pub use nusa::contracts::RunStatus;
use postgres::GenericClient;
pub use uuid::Uuid;

/// Scope from an upstream authorization decision, never directly from a request.
/// This value describes scope; constructing it is not an authorization check.
#[derive(Debug, Clone, Copy)]
pub struct ProjectScope {
    pub tenant_id: Uuid,
    pub project_id: Uuid,
}

#[derive(Debug, PartialEq, Eq)]
pub struct ProjectRow {
    pub project_id: Uuid,
    pub name: String,
}

#[derive(Debug, PartialEq, Eq)]
pub struct RunRow {
    pub project_id: Uuid,
    pub run_id: Uuid,
    pub status: RunStatus,
    pub state_version: u32,
}

/// Intentionally excludes database errors that might contain configuration or data.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ReadError {
    QueryFailed,
    InvalidRow,
}

impl std::fmt::Display for ReadError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(match self {
            Self::QueryFailed => "PostgreSQL lookup failed",
            Self::InvalidRow => "PostgreSQL row does not match the read contract",
        })
    }
}

impl std::error::Error for ReadError {}

const PROJECT_SQL: &str = include_str!("project.sql");

const RUN_SQL: &str = include_str!("run.sql");

/// Missing and out-of-scope projects are both `Ok(None)`.
pub fn project(
    client: &mut impl GenericClient,
    scope: ProjectScope,
) -> Result<Option<ProjectRow>, ReadError> {
    client
        .query_opt(PROJECT_SQL, &[&scope.tenant_id, &scope.project_id])
        .map_err(|_| ReadError::QueryFailed)?
        .map(|row| {
            Ok(ProjectRow {
                project_id: row.try_get(0).map_err(|_| ReadError::InvalidRow)?,
                name: row.try_get(1).map_err(|_| ReadError::InvalidRow)?,
            })
        })
        .transpose()
}

/// Missing, out-of-scope, and legacy runs without a case are all `Ok(None)`.
pub fn run(
    client: &mut impl GenericClient,
    scope: ProjectScope,
    run_id: Uuid,
) -> Result<Option<RunRow>, ReadError> {
    client
        .query_opt(RUN_SQL, &[&scope.tenant_id, &scope.project_id, &run_id])
        .map_err(|_| ReadError::QueryFailed)?
        .map(|row| {
            let status: &str = row.try_get(2).map_err(|_| ReadError::InvalidRow)?;
            let version: i32 = row.try_get(3).map_err(|_| ReadError::InvalidRow)?;
            Ok(RunRow {
                project_id: row.try_get(0).map_err(|_| ReadError::InvalidRow)?,
                run_id: row.try_get(1).map_err(|_| ReadError::InvalidRow)?,
                status: map_status(status)?,
                state_version: state_version(version)?,
            })
        })
        .transpose()
}

fn state_version(version: i32) -> Result<u32, ReadError> {
    u32::try_from(version)
        .ok()
        .filter(|v| *v != 0)
        .ok_or(ReadError::InvalidRow)
}

fn map_status(status: &str) -> Result<RunStatus, ReadError> {
    Ok(match status {
        "queued" => RunStatus::Queued,
        "running" => RunStatus::Running,
        "succeeded" => RunStatus::Completed,
        "failed" => RunStatus::Failed,
        "cancelled" => RunStatus::Cancelled,
        "waiting_approval" => RunStatus::WaitingApproval,
        "stopping" => RunStatus::Stopping,
        "needs_review" => RunStatus::NeedsReview,
        _ => return Err(ReadError::InvalidRow),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn matches_existing_run_status_constraint() {
        let sql = include_str!("../../../../migration/versions/0006_contract_state.up.sql");
        let statuses = sql.split_once("ck_runs_status CHECK (status IN").unwrap().1;
        let statuses = statuses.split_once("));").unwrap().0;
        let statuses: Vec<_> = statuses.split('\'').skip(1).step_by(2).collect();
        let mapped: Vec<_> = statuses.iter().map(|s| map_status(s).unwrap()).collect();
        assert_eq!(
            mapped,
            [
                RunStatus::Queued,
                RunStatus::Running,
                RunStatus::Completed,
                RunStatus::Failed,
                RunStatus::Cancelled,
                RunStatus::WaitingApproval,
                RunStatus::Stopping,
                RunStatus::NeedsReview,
            ]
        );
        assert_eq!(map_status("COMPLETED"), Err(ReadError::InvalidRow));
    }

    #[test]
    fn rejects_nonpositive_state_version() {
        assert_eq!(state_version(1), Ok(1));
        assert_eq!(state_version(i32::MAX), Ok(i32::MAX as u32));
        assert_eq!(state_version(0), Err(ReadError::InvalidRow));
        assert_eq!(state_version(-1), Err(ReadError::InvalidRow));
    }
}
