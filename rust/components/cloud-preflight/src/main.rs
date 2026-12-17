//! Offline lint of a proposed VM deployment. Never load credentials or apply changes.
use std::collections::BTreeMap;
use std::io::{self, Read};
use std::process::ExitCode;

const LIMIT: u64 = 8192;
const ROLES: [&str; 8] = [
    "postgres",
    "migrate",
    "api",
    "web",
    "worker",
    "broker",
    "subscription-gateway",
    "sandbox-runner",
];

fn registry_ok(host: &str) -> bool {
    host.len() <= 253
        && host.contains('.')
        && host.split('.').all(|part| {
            (1..=63).contains(&part.len())
                && !part.starts_with('-')
                && !part.ends_with('-')
                && part
                    .bytes()
                    .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-')
        })
        && host
            .rsplit('.')
            .next()
            .is_some_and(|s| s.bytes().all(|b| b.is_ascii_lowercase()))
}

fn parse(input: &str) -> Result<BTreeMap<&str, &str>, &'static str> {
    let mut fields = BTreeMap::new();
    for line in input.lines() {
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let (key, value) = line.split_once('=').ok_or("expected key=value")?;
        if key.is_empty() || value.is_empty() || fields.insert(key, value).is_some() {
            return Err("empty or repeated field");
        }
    }
    Ok(fields)
}

fn validate(input: &str) -> Result<(), &'static str> {
    let mut fields = parse(input)?;
    match (fields.remove("provider"), fields.remove("region")) {
        (Some("aws"), Some("ap-southeast-3"))
        | (Some("gcp"), Some("asia-southeast2"))
        | (Some("oci"), Some("ap-singapore-1")) => (),
        _ => return Err("unsupported provider / region"),
    }
    for (key, expected) in [
        ("profile", "private-vm-v1"),
        ("web_bind", "127.0.0.1:3179"),
        ("api_bind", "127.0.0.1:1379"),
        ("internal_publish", "none"),
        ("database", "nusa"),
        ("db_application_ref", "secret:nusa/db/application"),
        ("db_admin_ref", "secret:nusa/db/admin"),
        ("dispatch", "offline"),
    ] {
        if fields.remove(key) != Some(expected) {
            return Err(key);
        }
    }
    let registry = fields
        .remove("registry")
        .filter(|s| registry_ok(s))
        .ok_or("expected registry DNS name")?;
    for role in ROLES {
        let key = format!("image.{role}");
        let prefix = format!("{registry}/nusa/{role}@sha256:");
        let digest = fields
            .remove(key.as_str())
            .and_then(|v| v.strip_prefix(&prefix))
            .ok_or(role)?;
        if digest.len() != 64
            || !digest
                .bytes()
                .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
            || digest.bytes().all(|b| b == b'0')
        {
            return Err(role);
        }
    }
    if !fields.is_empty() {
        return Err("unknown field");
    }
    Ok(())
}

fn check() -> Result<(), &'static str> {
    if std::env::args_os().len() != 1 {
        return Err("read a profile from stdin; no arguments");
    }
    let mut input = String::new();
    let n = io::stdin()
        .lock()
        .take(LIMIT + 1)
        .read_to_string(&mut input)
        .map_err(|_| "expected UTF-8 input")?;
    if n as u64 > LIMIT {
        return Err("input exceeds 8192 bytes");
    }
    validate(&input)
}

fn main() -> ExitCode {
    match check() {
        Ok(()) => {
            println!("profile syntax valid; 8 image pins; deployment not verified");
            ExitCode::SUCCESS
        }
        Err(reason) => {
            eprintln!("invalid profile: {reason}");
            ExitCode::FAILURE
        }
    }
}
