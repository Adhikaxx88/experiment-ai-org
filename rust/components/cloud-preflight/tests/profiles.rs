use std::io::Write;
use std::process::{Command, Stdio};

const AWS: &str = include_str!("../profiles/aws.example");

fn probe(data: impl AsRef<[u8]>, ok: bool) {
    let mut child = Command::new(env!("CARGO_BIN_EXE_nusa-cloud-preflight"))
        .env_clear()
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(data.as_ref())
        .unwrap();
    let result = child.wait_with_output().unwrap();
    assert_eq!(result.status.code(), Some(if ok { 0 } else { 1 }));
    if ok {
        assert!(result.stderr.is_empty());
        assert!(
            String::from_utf8(result.stdout)
                .unwrap()
                .contains("deployment not verified")
        );
    } else {
        assert!(result.stdout.is_empty());
        let error = String::from_utf8(result.stderr).unwrap();
        assert!(error.starts_with("invalid profile: "));
        assert!(!error.contains("CANARY"));
    }
}

#[test]
fn offline_profiles() {
    for input in [
        AWS,
        include_str!("../profiles/gcp.example"),
        include_str!("../profiles/oci.example"),
    ] {
        probe(input, true);
        probe(input.replace('\n', "\r\n"), true);
    }
}
#[test]
fn require_every_field() {
    for line in AWS.lines().filter(|s| !s.starts_with('#')) {
        probe(AWS.replace(line, ""), false);
    }
}
#[test]
fn closed_schema_and_no_echo() {
    for line in [
        "provider=aws",
        "internal_publish=none",
        "CANARY=secret",
        "db_password=CANARY",
        "worker_bind=127.0.0.1:1437",
        "CANARY",
        "=CANARY",
    ] {
        probe(format!("{AWS}{line}"), false);
    }
}
#[test]
fn private_contract() {
    for (from, to) in [
        ("provider=aws", "provider=oci"),
        ("127.0.0.1:3179", "0.0.0.0:3179"),
        ("127.0.0.1:1379", "[::]:1379"),
        ("publish=none", "publish=broker"),
        ("database=nusa", "database=dev"),
        ("secret:nusa/db/admin", "postgres://CANARY@db"),
        ("secret:nusa/db/application", "secret:nusa/db/admin"),
        ("dispatch=offline", "dispatch=live"),
    ] {
        probe(AWS.replace(from, to), false);
    }
}
#[test]
fn image_integrity_constraints() {
    let digest = AWS
        .lines()
        .find(|s| s.starts_with("image.api="))
        .unwrap()
        .split_once("@sha256:")
        .unwrap()
        .1;
    for invalid in [
        "0".repeat(64),
        digest.to_uppercase(),
        digest[..63].to_string(),
        format!("{digest}a"),
        "x".repeat(64),
    ] {
        probe(AWS.replace(digest, &invalid), false);
    }
    for (from, to) in [
        ("registry.example.invalid", "CANARY@host.invalid"),
        ("registry.example.invalid", "host..invalid"),
        ("/nusa/api@", "/nusa/web@"),
        ("/nusa/api@sha256:", "/nusa/api:latest"),
        (
            "registry.example.invalid/nusa/api",
            "foreign.invalid/nusa/api",
        ),
    ] {
        probe(AWS.replace(from, to), false);
    }
}
#[test]
fn bounded_utf8() {
    let input = format!("{AWS}#{}", "a".repeat(8192 - AWS.len() - 1));
    probe(&input, true);
    probe(format!("{input}a"), false);
    probe([0xff], false);
}
