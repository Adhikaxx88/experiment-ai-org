use nusa_plugin_catalog::{Action::*, Grant, Manifest, Principal};
use nusa_plugin_compat::{Audit, Reason, Script, Verdict, probe};

const HOST: Principal<'static> = Principal {
    tenant: "tenant-private",
    project: "proj-private",
    subject: "subject-private",
};
const MCP: &str = r#"{"schema":1,"id":"mock","version":"1.0.0","source":"mcp","sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","actions":["get_issue","get_build","search_docs"],"scopes":["issues:read","builds:read","docs:read"]}"#;
const INPUT: &str = r#"{"id":1}"#;
const REPLY: &str = r#"{"id":1,"title":"title-private"}"#;

fn grant(m: &Manifest) -> Grant<'_> {
    Grant {
        principal: HOST,
        reviewed: m,
        action: GetIssue,
        enabled: true,
    }
}

fn check_invalid(a: Audit<'_>, reason: Reason) {
    assert_eq!(a.verdict, Verdict::Invalid);
    assert_eq!(a.reason, reason);
    assert_eq!(a.dispatches, 0);
}

fn script() -> Script<'static> {
    Script {
        elapsed_ms: 99,
        reply: REPLY,
    }
}

#[test]
fn require_known_scopes_and_mcp() {
    let m = Manifest::parse(MCP).unwrap();
    for bad in [
        MCP.replace("issues:read", "issues:write"),
        MCP.replace("\"issues:read\",", ""),
        MCP.replace("mcp", "builtin"),
        MCP.replace("get_issue", "get_secret"),
    ] {
        check_invalid(
            probe(&bad, HOST, Some(&grant(&m)), GetIssue, INPUT, 100, script()),
            Reason::Metadata,
        );
    }
}

#[test]
fn require_exact_matching_review() {
    let m = Manifest::parse(MCP).unwrap();
    let check = |s: &str, g: Option<&Grant<'_>>| {
        check_invalid(
            probe(s, HOST, g, GetIssue, INPUT, 100, script()),
            Reason::Grant,
        )
    };
    check(MCP, None);
    check(
        MCP,
        Some(&Grant {
            enabled: false,
            ..grant(&m)
        }),
    );
    check(
        MCP,
        Some(&Grant {
            action: GetBuild,
            ..grant(&m)
        }),
    );
    for principal in [
        Principal {
            tenant: "other",
            ..HOST
        },
        Principal {
            project: "other",
            ..HOST
        },
        Principal {
            subject: "other",
            ..HOST
        },
    ] {
        check(
            MCP,
            Some(&Grant {
                principal,
                ..grant(&m)
            }),
        );
    }
    for bad in [
        MCP.replace("1.0.0", "1.0.1"),
        MCP.replace("aa", "bb"),
        MCP.replace("mock", "other"),
    ] {
        check(&bad, Some(&grant(&m)));
    }
}

#[test]
fn reject_invalid_requests_without_dispatch() {
    let m = Manifest::parse(MCP).unwrap();
    for raw in [
        "[1]",
        "{}",
        r#"{"id":1,"id":1}"#,
        r#"{"id":0}"#,
        r#"{"id":1,"other":0}"#,
        &format!("{}{INPUT}", " ".repeat(8192)),
    ] {
        check_invalid(
            probe(MCP, HOST, Some(&grant(&m)), GetIssue, raw, 100, script()),
            Reason::Request,
        );
    }
    let g = Grant {
        action: SearchDocs,
        ..grant(&m)
    };
    check_invalid(
        probe(
            MCP,
            HOST,
            Some(&g),
            SearchDocs,
            r#"{"query":" "}"#,
            100,
            script(),
        ),
        Reason::Request,
    );
}

#[test]
fn deadline_is_exclusive_no_retry() {
    let m = Manifest::parse(MCP).unwrap();
    let run = |limit| {
        probe(
            MCP,
            HOST,
            Some(&grant(&m)),
            GetIssue,
            INPUT,
            limit,
            script(),
        )
    };
    for limit in [0, 30001] {
        check_invalid(run(limit), Reason::Deadline);
    }
    for limit in [98, 99] {
        let a = run(limit);
        assert_eq!(
            (a.dispatches, a.verdict, a.reason),
            (1, Verdict::Fail, Reason::Timeout)
        );
    }
    assert_eq!(run(100).verdict, Verdict::Pass);
}

#[test]
fn strict_outputs_match_each_action() {
    let m = Manifest::parse(MCP).unwrap();
    for (action, input, good, bad) in [
        (GetIssue, INPUT, REPLY, r#"{"id":2,"title":"other"}"#),
        (
            GetBuild,
            INPUT,
            r#"{"id":1,"status":"passed"}"#,
            r#"{"id":1,"status":"unknown"}"#,
        ),
        (
            SearchDocs,
            r#"{"query":"query-private"}"#,
            r#"{"hits":["result-private"]}"#,
            r#"{"hits":[],"token":"private"}"#,
        ),
    ] {
        let g = Grant {
            action,
            ..grant(&m)
        };
        for (reply, expected) in [
            (good, Reason::Ok),
            (bad, Reason::Response),
            ("not-json-private", Reason::Response),
        ] {
            let a = probe(
                MCP,
                HOST,
                Some(&g),
                action,
                input,
                100,
                Script {
                    reply,
                    elapsed_ms: 1,
                },
            );
            let json = serde_json::to_string(&a).unwrap();
            assert!(!json.contains("private"));
            assert!(json.contains("1.0.0"));
            assert_eq!(a.dispatches, 1);
            assert_eq!(
                a.verdict,
                if expected == Reason::Ok {
                    Verdict::Pass
                } else {
                    Verdict::Fail
                }
            );
            assert_eq!(a.reason, expected);
        }
    }
}

#[test]
fn invalid_reports_omit_candidate_data() {
    let a = probe("private", HOST, None, GetIssue, "private", 1, script());
    assert_eq!(
        serde_json::to_string(&a).unwrap(),
        r#"{"verdict":"INVALID","reason":"metadata","action":"get_issue","reviewed":null,"timeout_ms":1,"dispatches":0}"#
    );
}
