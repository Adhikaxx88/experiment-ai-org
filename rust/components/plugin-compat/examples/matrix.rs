//! Streaming synthetic workload. No real grants or plugins.
use nusa_plugin_catalog::{Action, Grant, Manifest, Principal};
use nusa_plugin_compat::{Script, Verdict, probe};

fn main() {
    let principal = Principal {
        tenant: "demo",
        project: "compat",
        subject: "runner",
    };
    let mut counts = [0usize; 4];
    for i in 1..=1000 {
        // Construct the review from fixture constants, not from any external candidate.
        let raw = format!(
            r#"{{"schema":1,"id":"mock-{i}","version":"1.0.{i}","source":"mcp","sha256":"{i:064x}","scopes":["issues:read"],"actions":["get_issue"]}}"#
        );
        let reviewed = Manifest::parse(&raw).expect("fixture");
        let action = Action::GetIssue;
        let grant = Grant {
            principal,
            reviewed: &reviewed,
            action,
            enabled: true,
        };
        for (allowed, elapsed_ms, expected) in [
            (true, 10, Verdict::Pass),
            (true, 20, Verdict::Fail),
            (false, 10, Verdict::Invalid),
        ] {
            let a = probe(
                &raw,
                principal,
                allowed.then_some(&grant),
                action,
                r#"{"id":7}"#,
                20,
                Script {
                    elapsed_ms,
                    reply: r#"{"id":7,"title":"demo"}"#,
                },
            );
            assert_eq!(a.verdict, expected);
            assert_eq!(a.dispatches, u8::from(allowed));
            counts[match a.verdict {
                Verdict::Pass => 0,
                Verdict::Fail => 1,
                Verdict::Invalid => 2,
            }] += 1;
            counts[3] += usize::from(a.dispatches);
        }
    }
    let [pass, fail, invalid, calls] = counts;
    println!(
        "synthetic_versions=1000 PASS={pass} FAIL={fail} INVALID={invalid} scripted_dispatches={calls}"
    );
}
