use nusa::contracts::{Case, Risk, Run, RunStatus};
use serde_json::{json, Value};

fn records() -> Value {
    serde_json::from_str(include_str!("../../../tests/t02/records.json")).unwrap()
}

fn accepted(name: &str, record: &Value) -> bool {
    let bytes = serde_json::to_vec(record).unwrap();
    match name {
        "Case" => Case::read(&bytes).is_ok(),
        "Run" => Run::read(&bytes).is_ok(),
        _ => panic!("unexpected type"),
    }
}

#[test]
fn shared_go_python_records_round_trip() {
    let records = records();
    let case = Case::read(&serde_json::to_vec(&records["Case"]).unwrap()).unwrap();
    let run = Run::read(&serde_json::to_vec(&records["Run"]).unwrap()).unwrap();
    assert_eq!(case.case_id, run.case_id);
    assert_eq!(case.scope.project, run.project_id);
    assert_eq!(case.risk, Risk::Consequential);
    assert_eq!(run.status, RunStatus::WaitingApproval);
    assert_eq!(json!(case), records["Case"]);
    assert_eq!(json!(run), records["Run"]);
}

#[test]
fn reject_all_shared_invalid_case_and_run_mutations() {
    let invalid: Vec<(String, Value)> =
        serde_json::from_str(include_str!("../../../tests/t02/invalid.json")).unwrap();
    let mut checked = 0;
    for (name, patch) in invalid {
        if !matches!(name.as_str(), "Case" | "Run") {
            continue;
        }
        let mut record = records()[&name].clone();
        record
            .as_object_mut()
            .unwrap()
            .extend(patch.as_object().unwrap().clone());
        assert!(!accepted(&name, &record));
        checked += 1;
    }
    assert!(checked >= 8);
}

#[test]
fn require_each_field_and_reject_unknown_versions_and_fields() {
    for name in ["Case", "Run"] {
        let original = records()[name].clone();
        for key in original.as_object().unwrap().keys() {
            let mut record = original.clone();
            record.as_object_mut().unwrap().remove(key);
            assert!(!accepted(name, &record), "{name}.{key}");
        }
        for field in ["schema_version", "oracle"] {
            let mut record = original.clone();
            record[field] = json!("2.0");
            assert!(!accepted(name, &record));
        }
    }
}

#[test]
fn all_schema_risks_and_statuses_are_accepted_as_strings_only() {
    let schema: Value =
        serde_json::from_str(include_str!("../../../contracts/v1/contracts.schema.json")).unwrap();
    for (name, field, kind) in [("Run", "status", "RunStatus"), ("Case", "risk", "Risk")] {
        for variant in schema["$defs"][kind]["enum"].as_array().unwrap() {
            let mut record = records()[name].clone();
            record[field] = variant.clone();
            assert!(accepted(name, &record));
            record[field] = json!({(variant.as_str().unwrap()):null});
            assert!(!accepted(name, &record));
        }
    }
}

#[test]
fn integral_json_numbers_do_not_round() {
    let input = records()["Run"].to_string();
    for (value, expected) in [
        ("3.0", true),
        ("10e-1", true),
        ("1e-1", false),
        ("3.000000000000000001", false),
        ("2147483647", true),
        ("2147483648", false),
        ("1e999", false),
        ("1e0000", false),
        ("false", false),
        ("\"3\"", false),
    ] {
        let raw = input.replace("\"state_version\":3", &format!("\"state_version\":{value}"));
        assert_eq!(Run::read(raw.as_bytes()).is_ok(), expected, "{value}");
    }
}

#[test]
fn nested_fields_and_duplicate_keys_are_strict() {
    let input = records()["Run"].to_string();
    for invalid in [
        input.replace(
            "\"max_requests\":10",
            "\"max_requests\":10,\"max_requests\":11",
        ),
        input.replace("\"status\":", "\"status\":\"FAILED\",\"status\":"),
        format!("{input}null"),
    ] {
        assert!(Run::read(invalid.as_bytes()).is_err());
    }
    let mut run = records()["Run"].clone();
    run["limits"] = json!([90000, 10]);
    assert!(!accepted("Run", &run));
    run["limits"] = json!({"business_cents":0,"max_requests":1,"extra":0});
    assert!(!accepted("Run", &run));
}

#[test]
fn key_uuid_text_and_collection_bounds() {
    let mut case = records()["Case"].clone();
    case["goal"] = json!("é".repeat(4096));
    case["case_id"] = json!("A:/-._".to_string() + &"x".repeat(122));
    case["input_refs"] = json!([]);
    case["evidence"] = json!(vec!["r"; 128]);
    assert!(accepted("Case", &case));
    for (key, bad) in [
        ("case_id", json!("-bad")),
        ("case_id", json!("id\n")),
        ("case_id", json!("a".repeat(129))),
        ("goal", json!("é".repeat(4097))),
        ("success_criteria", json!([])),
        ("evidence", json!(vec!["r"; 129])),
        ("input_refs", json!(vec!["r"; 129])),
    ] {
        let mut record = case.clone();
        record[key] = bad;
        assert!(!accepted("Case", &record));
    }
    case["scope"]["project"] = json!("10000000-0000-4000-A000-000000000001");
    assert!(!accepted("Case", &case));
}
