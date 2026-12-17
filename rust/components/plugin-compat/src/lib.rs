#![forbid(unsafe_code)]
//! In-memory contract probes. Reports never authorize plugin use.

use nusa_plugin_catalog::{Action, Grant, Manifest, Principal, Source};
use serde::{Deserialize, Serialize, de::DeserializeOwned};
use std::num::NonZeroU64;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Lookup {
    id: NonZeroU64,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Search {
    query: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Issue {
    id: NonZeroU64,
    title: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Results {
    hits: Vec<String>,
}

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum Status {
    Pending,
    Running,
    Passed,
    Failed,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Build {
    id: NonZeroU64,
    status: Status,
}

fn object<T: DeserializeOwned>(raw: &str) -> Option<T> {
    if raw.len() > 8192 || !raw.trim_start().starts_with('{') {
        return None;
    }
    serde_json::from_str(raw).ok()
}

fn text_valid(s: &str) -> bool {
    s.len() <= 256 && !s.trim().is_empty() && !s.chars().any(char::is_control)
}

enum Request {
    Issue(NonZeroU64),
    Search,
    Build(NonZeroU64),
}

impl Request {
    fn parse(action: Action, raw: &str) -> Option<Self> {
        match action {
            Action::GetIssue => Some(Self::Issue(object::<Lookup>(raw)?.id)),
            Action::GetBuild => Some(Self::Build(object::<Lookup>(raw)?.id)),
            Action::SearchDocs => text_valid(&object::<Search>(raw)?.query).then_some(Self::Search),
        }
    }

    fn matches(&self, raw: &str) -> bool {
        match self {
            Self::Issue(id) => {
                object::<Issue>(raw).is_some_and(|r| r.id == *id && text_valid(&r.title))
            }
            Self::Search => object::<Results>(raw)
                .is_some_and(|r| r.hits.len() <= 20 && r.hits.iter().all(|s| text_valid(s))),
            Self::Build(id) => object::<Build>(raw).is_some_and(|r| {
                let Build {
                    id: actual,
                    status: _status,
                } = r;
                actual == *id
            }),
        }
    }
}

#[derive(Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "UPPERCASE")]
pub enum Verdict {
    Pass,
    Fail,
    Invalid,
}

#[derive(Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Ok,
    Metadata,
    Grant,
    Deadline,
    Request,
    Timeout,
    Response,
}

#[derive(Debug, Serialize)]
pub struct Audit<'a> {
    pub verdict: Verdict,
    pub reason: Reason,
    pub action: &'static str,
    pub reviewed: Option<Pin<'a>>,
    pub timeout_ms: u32,
    pub dispatches: u8,
}

#[derive(Debug, Serialize)]
pub struct Pin<'a> {
    id: &'a str,
    version: &'a str,
    sha256: &'a str,
}

/// Only synthetic inputs. No network, sleep or plugin code.
pub struct Script<'a> {
    pub elapsed_ms: u32,
    pub reply: &'a str,
}

impl Script<'_> {
    fn dispatch(self, request: Request, audit: &mut Audit<'_>) -> Reason {
        audit.dispatches += 1;
        if self.elapsed_ms >= audit.timeout_ms {
            Reason::Timeout
        } else if request.matches(self.reply) {
            Reason::Ok
        } else {
            Reason::Response
        }
    }
}

/// caller and grant come from the trusted test host, never from candidate JSON.
/// Exactly one metadata-only report, even when preflight rejects the case.
pub fn probe<'a>(
    candidate: &str,
    caller: Principal<'_>,
    grant: Option<&Grant<'a>>,
    action: Action,
    request: &str,
    timeout_ms: u32,
    script: Script<'_>,
) -> Audit<'a> {
    let mut audit = Audit {
        verdict: Verdict::Invalid,
        reason: Reason::Metadata,
        action: match action {
            Action::GetIssue => "get_issue",
            Action::GetBuild => "get_build",
            Action::SearchDocs => "search_docs",
        },
        reviewed: grant.map(|g| Pin {
            id: g.reviewed.id(),
            version: g.reviewed.version(),
            sha256: g.reviewed.sha256(),
        }),
        timeout_ms,
        dispatches: 0,
    };
    let Ok(m) = Manifest::parse(candidate) else {
        return audit;
    };
    if m.source() != &Source::Mcp {
        return audit;
    }
    if !m.eligible(caller, action, grant) {
        audit.reason = Reason::Grant;
        return audit;
    }
    if !(1..=30_000).contains(&timeout_ms) {
        audit.reason = Reason::Deadline;
        return audit;
    }
    let Some(req) = Request::parse(action, request) else {
        audit.reason = Reason::Request;
        return audit;
    };
    audit.reason = script.dispatch(req, &mut audit);
    audit.verdict = if audit.reason == Reason::Ok {
        Verdict::Pass
    } else {
        Verdict::Fail
    };
    audit
}
