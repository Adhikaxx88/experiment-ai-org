#![doc = include_str!("../README.md")]
//! Local discovery metadata only. A search hit is never an execution grant.
#![forbid(unsafe_code)]

use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    InvalidIdentity,
    InvalidTag,
    DuplicateRelease,
    WrongSource,
    BadCursor,
    Incomplete,
    Limit,
}

/// Prepared by the host. Tags are local search terms, not model input.
#[derive(Debug)]
pub struct Release {
    pub name: String,
    pub version: String,
    pub tags: Vec<String>,
}

pub struct Page {
    pub registry: String,
    pub snapshot: String,
    pub cursor: Option<String>,
    pub next: Option<String>,
    pub entries: Vec<Release>,
}

type Versions = BTreeMap<String, Vec<String>>;

pub struct Index {
    registry: String,
    snapshot: Option<String>,
    servers: BTreeMap<String, Versions>,
    releases: usize,
}

pub struct Hit<'a> {
    pub registry: &'a str,
    pub name: &'a str,
    versions: &'a Versions,
}

impl Hit<'_> {
    /// Lexical, not ranked by recency or trust.
    pub fn versions(&self) -> impl Iterator<Item = &str> {
        self.versions.keys().map(String::as_str)
    }
}

fn opaque(s: &str) -> bool {
    (1..=256).contains(&s.len()) && s.bytes().all(|b| b.is_ascii_graphic())
}

fn label(s: &str) -> bool {
    (1..=63).contains(&s.len())
        && !s.starts_with('-')
        && !s.ends_with('-')
        && s.bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-')
}

fn qualified(name: &str) -> bool {
    name.len() <= 255
        && name.split_once('/').is_some_and(|(publisher, server)| {
            publisher.contains('.')
                && publisher.split('.').all(label)
                && !server.is_empty()
                && server != "."
                && server != ".."
                && server
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
        })
}

fn alias(term: &str) -> &str {
    match term {
        "human resources" | "sdm" => "hr",
        "information technology" | "teknologi informasi" => "it",
        "quality assurance" => "qa",
        other => other,
    }
}

impl Index {
    /// One canonical host-supplied registry identifier per index.
    pub fn new(registry: &str) -> Result<Self, Error> {
        if registry.len() > 253 || !registry.split('.').all(label) {
            return Err(Error::InvalidIdentity);
        }
        Ok(Self {
            registry: registry.into(),
            snapshot: None,
            servers: BTreeMap::new(),
            releases: 0,
        })
    }

    pub fn snapshot(&self) -> Option<&str> {
        self.snapshot.as_deref()
    }
    pub fn server_count(&self) -> usize {
        self.servers.len()
    }
    pub fn release_count(&self) -> usize {
        self.releases
    }

    /// Build in isolation; only publish after a terminal page and matching row count.
    pub fn replace(
        &mut self,
        snapshot: &str,
        expected: usize,
        pages: impl IntoIterator<Item = Page>,
    ) -> Result<(), Error> {
        if !opaque(snapshot) || expected == 0 {
            return Err(Error::Incomplete);
        }
        if expected > 20_000 {
            return Err(Error::Limit);
        }
        let mut staged = Self::new(&self.registry)?;
        let mut seen = BTreeSet::new();
        let mut cursor = None;
        let mut finished = false;
        for page in pages {
            if page.registry != self.registry || page.snapshot != snapshot {
                return Err(Error::WrongSource);
            }
            if finished || cursor != page.cursor {
                return Err(Error::BadCursor);
            }
            if page.entries.is_empty() {
                return Err(Error::Incomplete);
            }
            if page.entries.len() > 500 || staged.releases + page.entries.len() > expected {
                return Err(Error::Limit);
            }
            cursor = page.next;
            if let Some(next) = &cursor {
                if !opaque(next) || !seen.insert(next.clone()) {
                    return Err(Error::BadCursor);
                }
            } else {
                finished = true;
            }
            for row in page.entries {
                staged.insert(row)?;
            }
        }
        if !finished || staged.releases != expected {
            return Err(Error::Incomplete);
        }
        staged.snapshot = Some(snapshot.into());
        *self = staged;
        Ok(())
    }

    fn insert(&mut self, row: Release) -> Result<(), Error> {
        if !qualified(&row.name) || !opaque(&row.version) {
            return Err(Error::InvalidIdentity);
        }
        if row.tags.len() > 12 {
            return Err(Error::Limit);
        }
        let mut tags = Vec::with_capacity(row.tags.len());
        for tag in row.tags {
            if tag.is_empty()
                || tag.len() > 48
                || tag.trim() != tag
                || !tag
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b" -_".contains(&b))
            {
                return Err(Error::InvalidTag);
            }
            tags.push(alias(&tag.to_ascii_lowercase()).to_owned());
        }
        if self
            .servers
            .entry(row.name)
            .or_default()
            .insert(row.version, tags)
            .is_some()
        {
            return Err(Error::DuplicateRelease);
        }
        self.releases += 1;
        Ok(())
    }

    pub fn contains(&self, name: &str, version: &str) -> bool {
        self.servers
            .get(name)
            .is_some_and(|v| v.contains_key(version))
    }

    /// Exact tag/alias, full name or basename. Return one hit per server,
    /// showing all its versions, even when a tag matches only one release.
    pub fn search<'a>(&'a self, query: &str) -> impl Iterator<Item = Hit<'a>> + use<'a> {
        let query = if query.len() > 255 {
            String::new()
        } else {
            query.trim().to_ascii_lowercase()
        };
        self.servers.iter().filter_map(move |(name, versions)| {
            let term = alias(&query);
            let matched = name.eq_ignore_ascii_case(&query)
                || name
                    .rsplit('/')
                    .next()
                    .is_some_and(|s| s.eq_ignore_ascii_case(&query))
                || versions.values().flatten().any(|t| t == term);
            matched.then_some(Hit {
                registry: &self.registry,
                name,
                versions,
            })
        })
    }
}
