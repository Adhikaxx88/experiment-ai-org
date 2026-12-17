//! Offline proposal validation. This crate cannot apply a prompt.
#![forbid(unsafe_code)]

use serde::{Deserialize, Serialize};
use serde_json::value::RawValue;
use sha2::{Digest, Sha256};

const MAX_REQUEST: usize = 16 * 1024;
const MAX_TEXT: usize = 4096;

#[derive(Debug, PartialEq, Eq)]
pub enum Rejection {
    Oversize,
    Shape,
    Identifier,
    Version,
    Text,
    StaleBaseline,
    NoChange,
}

fn valid_id(raw: &str) -> bool {
    (1..=64).contains(&raw.len())
        && raw.as_bytes()[0].is_ascii_alphanumeric()
        && raw
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
}

fn validate_text(text: &str) -> Result<(), Rejection> {
    if text.len() > MAX_TEXT {
        return Err(Rejection::Oversize);
    }
    if text.trim().is_empty()
        || text
            .chars()
            .any(|c| c.is_control() && !matches!(c, '\n' | '\t'))
    {
        return Err(Rejection::Text);
    }
    Ok(())
}

#[derive(Clone, PartialEq, Eq, Serialize)]
pub struct Revision {
    prompt_id: String,
    version: u32,
    sha256: String,
}

#[derive(Serialize)]
pub struct Baseline {
    revision: Revision,
    task_instructions: String,
    output_guidance: String,
}

fn revision(id: &str, version: u32, task: &str, output: &str) -> Revision {
    let mut hash = Sha256::new();
    hash.update(b"nusa.prompt-candidate.v1\0");
    hash.update(version.to_be_bytes());
    for part in [id, task, output] {
        // All callers have already validated the byte lengths.
        hash.update((part.len() as u32).to_be_bytes());
        hash.update(part.as_bytes());
    }
    Revision {
        prompt_id: id.into(),
        version,
        sha256: format!("{:x}", hash.finalize()),
    }
}

impl Baseline {
    /// Load only the two editable fields from a trusted pinned prompt snapshot.
    pub fn from_snapshot(
        id: &str,
        version: u32,
        task_instructions: &str,
        output_guidance: &str,
    ) -> Result<Self, Rejection> {
        if !valid_id(id) {
            return Err(Rejection::Identifier);
        }
        if version == 0 {
            return Err(Rejection::Version);
        }
        validate_text(task_instructions)?;
        validate_text(output_guidance)?;
        Ok(Self {
            revision: revision(id, version, task_instructions, output_guidance),
            task_instructions: task_instructions.into(),
            output_guidance: output_guidance.into(),
        })
    }

    pub fn digest(&self) -> &str {
        &self.revision.sha256
    }
}

/// Provenance is an assertion from a trusted offline caller, not proof of identity.
pub struct Provenance<'a> {
    pub proposer_id: &'a str,
    pub evidence_ref: &'a str,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Proposal {
    baseline_sha256: String,
    candidate_version: u32,
    edits: Box<RawValue>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Edits {
    #[serde(default, deserialize_with = "present_string")]
    task_instructions: Option<String>,
    #[serde(default, deserialize_with = "present_string")]
    output_guidance: Option<String>,
}

fn present_string<'de, D>(d: D) -> Result<Option<String>, D::Error>
where
    D: serde::Deserializer<'de>,
{
    String::deserialize(d).map(Some)
}

/// Only serializable for offline comparison, with no promotion/dispatch API.
#[derive(Serialize)]
pub struct OfflineCandidate {
    disposition: &'static str,
    baseline: Revision,
    candidate: Revision,
    proposer_id: String,
    evidence_ref: String,
    task_instructions: String,
    output_guidance: String,
}

pub fn propose(
    baseline: &Baseline,
    provenance: Provenance<'_>,
    request: &[u8],
) -> Result<OfflineCandidate, Rejection> {
    if request.len() > MAX_REQUEST {
        return Err(Rejection::Oversize);
    }
    // Serde struct parsing rejects unknown/duplicated fields. Errors are not echoed.
    if request.iter().find(|b| !b.is_ascii_whitespace()) != Some(&b'{') {
        return Err(Rejection::Shape);
    }
    let p: Proposal = serde_json::from_slice(request).map_err(|_| Rejection::Shape)?;
    if !p.edits.get().starts_with('{') {
        return Err(Rejection::Shape);
    }
    let edits: Edits = serde_json::from_str(p.edits.get()).map_err(|_| Rejection::Shape)?;
    if !valid_id(provenance.proposer_id) || !valid_id(provenance.evidence_ref) {
        return Err(Rejection::Identifier);
    }
    if p.baseline_sha256 != baseline.digest() {
        return Err(Rejection::StaleBaseline);
    }
    if baseline.revision.version.checked_add(1) != Some(p.candidate_version) {
        return Err(Rejection::Version);
    }
    let task = edits
        .task_instructions
        .as_deref()
        .unwrap_or(&baseline.task_instructions);
    let output = edits
        .output_guidance
        .as_deref()
        .unwrap_or(&baseline.output_guidance);
    validate_text(task)?;
    validate_text(output)?;
    if task == baseline.task_instructions && output == baseline.output_guidance {
        return Err(Rejection::NoChange);
    }

    Ok(OfflineCandidate {
        disposition: "offline_comparison_only",
        baseline: baseline.revision.clone(),
        candidate: revision(
            &baseline.revision.prompt_id,
            p.candidate_version,
            task,
            output,
        ),
        proposer_id: provenance.proposer_id.into(),
        evidence_ref: provenance.evidence_ref.into(),
        task_instructions: task.into(),
        output_guidance: output.into(),
    })
}
