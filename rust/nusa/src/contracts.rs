//! Read-only projection of Case and Run from contracts/v1/contracts.schema.json.
//! Use the byte readers at the trust boundary. No execution or authorization here.
use serde::{de::DeserializeOwned, Deserialize, Serialize};
use serde_json::value::RawValue;

#[derive(Debug, PartialEq, Eq)]
pub struct InvalidRecord;

type Result<T> = std::result::Result<T, InvalidRecord>;

#[derive(Serialize, PartialEq, Eq, Debug)]
pub struct Key(String);

impl Key {
    pub fn as_str(&self) -> &str {
        &self.0
    }

    fn parse(s: String) -> Result<Self> {
        if s.len() <= 128
            && s.as_bytes().first().is_some_and(u8::is_ascii_alphanumeric)
            && s.bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"._:/-".contains(&b))
        {
            Ok(Self(s))
        } else {
            Err(InvalidRecord)
        }
    }
}

#[derive(Serialize, PartialEq, Eq, Debug)]
pub struct Uuid(String);

impl Uuid {
    pub fn as_str(&self) -> &str {
        &self.0
    }

    fn parse(s: String) -> Result<Self> {
        if s.len() == 36
            && s.bytes().enumerate().all(|(i, b)| match i {
                8 | 13 | 18 | 23 => b == b'-',
                _ => b.is_ascii_digit() || (b'a'..=b'f').contains(&b),
            })
        {
            Ok(Self(s))
        } else {
            Err(InvalidRecord)
        }
    }
}

#[derive(Serialize, Deserialize, PartialEq, Eq, Debug)]
#[serde(rename_all = "lowercase")]
pub enum Risk {
    Routine,
    Exploratory,
    Consequential,
    Strategic,
}

#[derive(Serialize, Deserialize, PartialEq, Eq, Debug)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum RunStatus {
    Queued,
    Running,
    Completed,
    Failed,
    Cancelled,
    WaitingApproval,
    Stopping,
    NeedsReview,
}

#[derive(Serialize)]
pub struct Limits {
    pub business_cents: u64,
    pub max_requests: u32,
}

#[derive(Serialize)]
pub struct Scope {
    pub project: Uuid,
    pub resources: Vec<Key>,
}

#[derive(Serialize)]
pub struct Case {
    pub schema_version: &'static str,
    pub case_id: Key,
    pub domain: Key,
    pub goal: String,
    pub owner: Key,
    pub scope: Scope,
    pub risk: Risk,
    pub input_refs: Vec<Key>,
    pub limits: Limits,
    pub success_criteria: Vec<String>,
    pub evidence: Vec<Key>,
}

#[derive(Serialize)]
pub struct Run {
    pub schema_version: &'static str,
    pub case_id: Key,
    pub project_id: Uuid,
    pub run_id: Uuid,
    pub config_version: Key,
    pub status: RunStatus,
    pub limits: Limits,
    pub state_version: u32,
}

// Require JSON objects: serde's derived structs also accept positional arrays.
// RawValue keeps duplicate keys visible and numeric spelling intact.
fn object<T: DeserializeOwned>(raw: &[u8]) -> Result<T> {
    if raw.len() > super::MAX_BYTES || raw.iter().find(|b| !b.is_ascii_whitespace()) != Some(&b'{')
    {
        return Err(InvalidRecord);
    }
    serde_json::from_slice(raw).map_err(|_| InvalidRecord)
}

// Match the Go decoder's bounded exact integers, including 1.0 and 10e-1.
// RawValue is already valid JSON. Never round through f64.
fn number(raw: &RawValue, min: u64, max: u64) -> Result<u64> {
    let s = raw.get();
    if s.len() > 64 {
        return Err(InvalidRecord);
    }
    let (mantissa, exponent) = match s.split_once(['e', 'E']) {
        Some((m, e)) if e.trim_start_matches(['+', '-']).len() <= 3 => {
            (m, e.parse::<i32>().map_err(|_| InvalidRecord)?)
        }
        Some(_) => return Err(InvalidRecord),
        None => (s, 0),
    };
    let (whole, frac) = mantissa.split_once('.').unwrap_or((mantissa, ""));
    let digits = format!("{whole}{frac}");
    let digits = digits.trim_start_matches('-').trim_start_matches('0');
    if digits.is_empty() && min == 0 {
        return Ok(0);
    }
    if s.starts_with('-') || digits.is_empty() || !digits.bytes().all(|b| b.is_ascii_digit()) {
        return Err(InvalidRecord);
    }
    let significant = digits.trim_end_matches('0');
    let shift = exponent - frac.len() as i32 + (digits.len() - significant.len()) as i32;
    let value = significant
        .parse::<u64>()
        .ok()
        .and_then(|n| n.checked_mul(10_u64.checked_pow(shift.try_into().ok()?)?))
        .filter(|v| (min..=max).contains(v))
        .ok_or(InvalidRecord)?;
    Ok(value)
}

fn limits(raw: &RawValue) -> Result<Limits> {
    #[derive(Deserialize)]
    #[serde(deny_unknown_fields)]
    struct Wire {
        business_cents: Box<RawValue>,
        max_requests: Box<RawValue>,
    }
    let w: Wire = object(raw.get().as_bytes())?;
    Ok(Limits {
        business_cents: number(&w.business_cents, 0, 9_007_199_254_740_991)?,
        max_requests: number(&w.max_requests, 1, 1_000_000)? as u32,
    })
}

fn keys(values: Vec<String>, required: bool) -> Result<Vec<Key>> {
    if required && values.is_empty() {
        return Err(InvalidRecord);
    }
    values.into_iter().map(Key::parse).collect()
}

fn text(value: String) -> Result<String> {
    if (1..=4096).contains(&value.chars().take(4097).count()) {
        Ok(value)
    } else {
        Err(InvalidRecord)
    }
}

impl Case {
    pub fn read(bytes: &[u8]) -> Result<Self> {
        use super::bounded;
        #[derive(Deserialize)]
        #[serde(deny_unknown_fields)]
        struct Wire {
            schema_version: String,
            case_id: String,
            domain: String,
            goal: String,
            owner: String,
            scope: Box<RawValue>,
            risk: String,
            limits: Box<RawValue>,
            #[serde(deserialize_with = "bounded::<_,_,128>")]
            input_refs: Vec<String>,
            #[serde(deserialize_with = "bounded::<_,_,128>")]
            success_criteria: Vec<String>,
            #[serde(deserialize_with = "bounded::<_,_,128>")]
            evidence: Vec<String>,
        }
        #[derive(Deserialize)]
        #[serde(deny_unknown_fields)]
        struct WireScope {
            project: String,
            #[serde(deserialize_with = "bounded::<_,_,128>")]
            resources: Vec<String>,
        }
        let w: Wire = object(bytes)?;
        if w.schema_version != "1.0" || w.success_criteria.is_empty() {
            return Err(InvalidRecord);
        }
        let scope: WireScope = object(w.scope.get().as_bytes())?;
        Ok(Self {
            schema_version: "1.0",
            case_id: Key::parse(w.case_id)?,
            domain: Key::parse(w.domain)?,
            goal: text(w.goal)?,
            owner: Key::parse(w.owner)?,
            scope: Scope {
                project: Uuid::parse(scope.project)?,
                resources: keys(scope.resources, true)?,
            },
            risk: Risk::deserialize(serde::de::value::StringDeserializer::<
                serde::de::value::Error,
            >::new(w.risk))
            .map_err(|_| InvalidRecord)?,
            limits: limits(&w.limits)?,
            input_refs: keys(w.input_refs, false)?,
            success_criteria: w
                .success_criteria
                .into_iter()
                .map(text)
                .collect::<Result<_>>()?,
            evidence: keys(w.evidence, true)?,
        })
    }
}

impl Run {
    pub fn read(bytes: &[u8]) -> Result<Self> {
        #[derive(Deserialize)]
        #[serde(deny_unknown_fields)]
        struct Wire {
            schema_version: String,
            case_id: String,
            run_id: String,
            project_id: String,
            config_version: String,
            status: String,
            limits: Box<RawValue>,
            state_version: Box<RawValue>,
        }
        let w: Wire = object(bytes)?;
        if w.schema_version != "1.0" {
            return Err(InvalidRecord);
        }
        Ok(Self {
            schema_version: "1.0",
            case_id: Key::parse(w.case_id)?,
            run_id: Uuid::parse(w.run_id)?,
            project_id: Uuid::parse(w.project_id)?,
            config_version: Key::parse(w.config_version)?,
            status: RunStatus::deserialize(serde::de::value::StringDeserializer::<
                serde::de::value::Error,
            >::new(w.status))
            .map_err(|_| InvalidRecord)?,
            limits: limits(&w.limits)?,
            state_version: number(&w.state_version, 1, 2_147_483_647)? as u32,
        })
    }
}
