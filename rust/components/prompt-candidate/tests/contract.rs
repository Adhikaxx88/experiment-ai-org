use nusa_prompt_candidate::{propose, Baseline, Provenance, Rejection};
use serde_json::{json, Value};

fn baseline() -> Baseline {
    Baseline::from_snapshot(
        "case-summary",
        7,
        "Summarize approved inputs",
        "Keep it short",
    )
    .unwrap()
}

fn source() -> Provenance<'static> {
    Provenance {
        proposer_id: "reviewer-01",
        evidence_ref: "evidence-83",
    }
}

fn evaluate(base: &Baseline, version: u32, edits: Value) -> Result<Value, Rejection> {
    let request =
        json!({"baseline_sha256": base.digest(), "candidate_version": version, "edits": edits});
    propose(base, source(), request.to_string().as_bytes())
        .map(|candidate| serde_json::to_value(candidate).unwrap())
}

#[test]
fn stable_output_pins_both_revisions_and_keeps_baseline() {
    let base = baseline();
    let edits = json!({"task_instructions": "Summarize approved inputs by section"});
    let before = serde_json::to_value(&base).unwrap();
    let a = evaluate(&base, 8, edits.clone()).unwrap();
    let b = evaluate(&base, 8, edits).unwrap();
    assert_eq!(a, b);
    assert_eq!(a["disposition"], "offline_comparison_only");
    assert_eq!(a["baseline"], before["revision"]);
    assert_eq!(a["candidate"]["prompt_id"], "case-summary");
    assert_eq!(a["candidate"]["version"], 8);
    assert_ne!(a["candidate"]["sha256"], a["baseline"]["sha256"]);
    assert_eq!(a["output_guidance"], "Keep it short");
    assert_eq!(a["proposer_id"], "reviewer-01");
    assert_eq!(a["evidence_ref"], "evidence-83");
    assert_eq!(before, serde_json::to_value(&base).unwrap());
    let other = evaluate(&base, 8, json!({"output_guidance":"One paragraph"})).unwrap();
    assert_ne!(a["candidate"]["sha256"], other["candidate"]["sha256"]);
}

#[test]
fn rejects_protected_and_unrecognized_fields_instead_of_ignoring_them() {
    let b = baseline();
    for key in [
        "system_prompt",
        "role",
        "policy",
        "tool_permissions",
        "evaluator",
        "hidden_data",
        "holdout",
        "model",
        "proposer_id",
        "Task_Instructions",
    ] {
        let mut edits = json!({"task_instructions":"new"});
        edits[key] = json!("string");
        assert_eq!(evaluate(&b, 8, edits), Err(Rejection::Shape));
        let mut root = json!({"baseline_sha256":b.digest(),"candidate_version":8,"edits":{"task_instructions":"new"}});
        root[key] = json!("string");
        assert!(matches!(
            propose(&b, source(), root.to_string().as_bytes()),
            Err(Rejection::Shape)
        ));
    }
}

#[test]
fn rejects_non_objects_duplicates_and_null_edits() {
    let b = baseline();
    for payload in [
        format!(r#"["{}",8,{{"output_guidance":"new"}}]"#, b.digest()),
        format!(
            r#"{{"baseline_sha256":"{}","candidate_version":8,"edits":["new","new"]}}"#,
            b.digest()
        ),
        format!(
            r#"{{"baseline_sha256":"{}","candidate_version":8,"edits":{{"output_guidance":"new","output_guidance":"other"}}}}"#,
            b.digest()
        ),
        format!(
            r#"{{"baseline_sha256":"{}","candidate_version":8,"edits":{{"task_instructions":null}}}}"#,
            b.digest()
        ),
    ] {
        assert!(matches!(
            propose(&b, source(), payload.as_bytes()),
            Err(Rejection::Shape)
        ));
    }
}

#[test]
fn rejects_stale_no_op_version_gap_and_bad_provenance() {
    let b = baseline();
    let request = json!({"baseline_sha256": b.digest(), "candidate_version": 8, "edits":{"output_guidance":"new"}}).to_string();
    let stale =
        Baseline::from_snapshot("case-summary", 7, "Different content", "Keep it short").unwrap();
    assert!(matches!(
        propose(&stale, source(), request.as_bytes()),
        Err(Rejection::StaleBaseline)
    ));
    assert!(matches!(
        propose(
            &b,
            Provenance {
                proposer_id: "fake/id",
                ..source()
            },
            request.as_bytes()
        ),
        Err(Rejection::Identifier)
    ));
    assert_eq!(
        evaluate(&b, 7, json!({"output_guidance":"new"})),
        Err(Rejection::Version)
    );
    assert_eq!(
        evaluate(&b, 9, json!({"output_guidance":"new"})),
        Err(Rejection::Version)
    );
    assert_eq!(evaluate(&b, 8, json!({})), Err(Rejection::NoChange));
}

#[test]
fn bounds_apply_to_utf8_bytes_and_full_request() {
    let b = baseline();
    assert!(evaluate(&b, 8, json!({"output_guidance":"é".repeat(2048)})).is_ok());
    assert_eq!(
        evaluate(&b, 8, json!({"output_guidance":"é".repeat(2049)})),
        Err(Rejection::Oversize)
    );
    assert!(matches!(
        propose(&b, source(), &vec![b' '; 16385]),
        Err(Rejection::Oversize)
    ));
    assert_eq!(
        evaluate(&b, 8, json!({"task_instructions":" \t\n"})),
        Err(Rejection::Text)
    );
    assert_eq!(
        evaluate(&b, 8, json!({"task_instructions":"a\u{0000}b"})),
        Err(Rejection::Text)
    );
}
