#![forbid(unsafe_code)]
//! Read-only metadata. A catalog match is NOT permission to execute a tool.

use serde::Deserialize;
use std::collections::BTreeSet;

#[derive(Debug, PartialEq, Eq)]
pub enum Invalid {
    Format,
    Pin,
    Scope,
    Action,
    Mismatch,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Source {
    Builtin,
    Mcp,
}

#[derive(Debug, PartialEq, Eq, Copy, Clone, Ord, PartialOrd)]
pub enum Scope {
    IssuesRead,
    DocsRead,
    BuildsRead,
}

#[derive(Debug, PartialEq, Eq, Copy, Clone, Ord, PartialOrd)]
pub enum Action {
    GetIssue,
    SearchDocs,
    GetBuild,
}

impl Action {
    pub fn required_scope(self) -> Scope {
        match self {
            Self::GetIssue => Scope::IssuesRead,
            Self::SearchDocs => Scope::DocsRead,
            Self::GetBuild => Scope::BuildsRead,
        }
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Wire {
    schema: u8,
    id: String,
    version: String,
    source: String,
    sha256: String,
    scopes: Vec<String>,
    actions: Vec<String>,
}

#[derive(Debug, PartialEq, Eq)]
pub struct Manifest {
    id: String,
    version: String,
    source: Source,
    sha256: String,
    actions: BTreeSet<Action>,
}

fn valid_id(s: &str) -> bool {
    (1..=64).contains(&s.len())
        && s.as_bytes()[0].is_ascii_lowercase()
        && s.bytes()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == b'-')
}

fn pinned(version: &str) -> bool {
    let mut parts = version.split('.');
    (0..3).all(|_| {
        parts
            .next()
            .is_some_and(|n| n.parse::<u32>().is_ok_and(|v| v.to_string() == n))
    }) && parts.next().is_none()
}

impl Manifest {
    /// Reject unknown fields, extra scopes, duplicate entries and floats/ranges.
    pub fn parse(input: &str) -> Result<Self, Invalid> {
        // Serde structs also accept positional arrays. Only JSON objects are valid here.
        if input.len() > 8192 || !input.trim_start().starts_with('{') {
            return Err(Invalid::Format);
        }
        let w: Wire = serde_json::from_str(input).map_err(|_| Invalid::Format)?;
        if w.schema != 1 || !valid_id(&w.id) {
            return Err(Invalid::Format);
        }
        let source = match w.source.as_str() {
            "builtin" => Source::Builtin,
            "mcp" => Source::Mcp,
            _ => return Err(Invalid::Format),
        };
        if !pinned(&w.version)
            || w.sha256.len() != 64
            || !w
                .sha256
                .bytes()
                .all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase())
        {
            return Err(Invalid::Pin);
        }
        let mut scopes = BTreeSet::new();
        for name in w.scopes {
            let scope = match name.as_str() {
                "issues:read" => Scope::IssuesRead,
                "docs:read" => Scope::DocsRead,
                "builds:read" => Scope::BuildsRead,
                _ => return Err(Invalid::Scope),
            };
            if !scopes.insert(scope) {
                return Err(Invalid::Scope);
            }
        }
        let mut actions = BTreeSet::new();
        for name in w.actions {
            let action = match name.as_str() {
                "get_issue" => Action::GetIssue,
                "search_docs" => Action::SearchDocs,
                "get_build" => Action::GetBuild,
                _ => return Err(Invalid::Action),
            };
            if !actions.insert(action) {
                return Err(Invalid::Action);
            }
        }
        let required = actions
            .iter()
            .map(|a| a.required_scope())
            .collect::<BTreeSet<_>>();
        if actions.is_empty() || required != scopes {
            return Err(Invalid::Mismatch);
        }
        Ok(Self {
            id: w.id,
            version: w.version,
            source,
            sha256: w.sha256,
            actions,
        })
    }

    pub fn id(&self) -> &str {
        &self.id
    }
    pub fn version(&self) -> &str {
        &self.version
    }
    pub fn source(&self) -> &Source {
        &self.source
    }
    pub fn sha256(&self) -> &str {
        &self.sha256
    }
    pub fn actions(&self) -> impl Iterator<Item = Action> + '_ {
        self.actions.iter().copied()
    }
}

/// IDs supplied by authenticated host context, never from a plugin.
#[derive(Debug, PartialEq, Eq, Clone, Copy)]
pub struct Principal<'a> {
    pub tenant: &'a str,
    pub project: &'a str,
    pub subject: &'a str,
}

impl Principal<'_> {
    fn valid(self) -> bool {
        [self.tenant, self.project, self.subject]
            .into_iter()
            .all(|s| {
                (1..=128).contains(&s.len())
                    && s.bytes()
                        .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'_' | b'-'))
            })
    }
}

/// Trusted project allow-list entry for ONE action on an exact, reviewed manifest.
pub struct Grant<'a> {
    pub principal: Principal<'a>,
    pub reviewed: &'a Manifest,
    pub action: Action,
    pub enabled: bool,
}

impl Manifest {
    /// The host must still verify artifact integrity and obtain a Broker decision.
    pub fn eligible(
        &self,
        caller: Principal<'_>,
        action: Action,
        grant: Option<&Grant<'_>>,
    ) -> bool {
        grant.is_some_and(|g| {
            g.enabled
                && caller.valid()
                && caller == g.principal
                && self == g.reviewed
                && action == g.action
                && self.actions.contains(&action)
        })
    }
}
