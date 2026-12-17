use std::process::{Command, Output};

fn run(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_nusa"))
        .current_dir(env!("CARGO_MANIFEST_DIR"))
        .args(args)
        .output()
        .unwrap()
}

#[test]
fn reports_package_version_without_a_plan() {
    let out = run(&["--version"]);
    assert_eq!(out.status.code(), Some(0));
    assert_eq!(
        out.stdout,
        concat!("nusa ", env!("CARGO_PKG_VERSION"), "\n").as_bytes()
    );
    assert!(out.stderr.is_empty());
}

#[test]
fn version_rejects_extra_arguments() {
    let out = run(&["--version", "tests/data/join.json"]);
    assert_eq!(out.status.code(), Some(2));
    assert!(out.stdout.is_empty());
    assert!(out.stderr.starts_with(b"usage:"));
}

#[test]
fn reports_task_count() {
    let out = run(&["check", "tests/data/join.json"]);
    assert!(out.status.success());
    assert_eq!(out.stdout, b"valid tasks=3\n");
    assert!(out.stderr.is_empty());
}

#[test]
fn no_private_input_in_diagnostics() {
    let out = run(&["check", "tests/data/cycle.json"]);
    assert_eq!(out.status.code(), Some(1));
    assert_eq!(out.stderr, b"cycle\n");
    assert!(out.stdout.is_empty());
}

#[test]
fn distinguishes_invocation_errors() {
    for args in [
        &[][..],
        &["check"],
        &["exec", "tests/data/join.json"],
        &["check", "tests/data/absent.json"],
        &["check", "tests/data/join.json", "extra"],
    ] {
        assert_eq!(run(args).status.code(), Some(2));
    }
}

#[test]
fn rejects_positional_arrays_and_extra_fields() {
    for input in [
        r#"[[["a","x",["ok"],"a",[]]]]"#,
        r#"{"tasks":[["a","x",["ok"],"a",[]]]}"#,
        r#"{"tasks":[{"key":"a","objective":"x","capability":"a","done_when":["ok"],"extra":true}]}"#,
        r#"{"tasks":[],"tasks":[]}"#,
    ] {
        assert!(nusa::check(input.as_bytes()).is_err());
    }
}
