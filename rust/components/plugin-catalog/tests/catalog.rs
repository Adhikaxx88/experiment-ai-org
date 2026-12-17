use nusa_plugin_catalog::{Action, Grant, Invalid, Manifest, Principal, Source};

fn sample() -> &'static str {
    include_str!("../README.md")
        .split_once("```json\n")
        .unwrap()
        .1
        .split_once("```")
        .unwrap()
        .0
}

const USER: Principal<'static> = Principal {
    tenant: "org-1",
    project: "private-1",
    subject: "agent-1",
};

fn grant(m: &Manifest) -> Grant<'_> {
    Grant {
        principal: USER,
        reviewed: m,
        action: Action::GetIssue,
        enabled: true,
    }
}

#[test]
fn documented_example_and_order() {
    let m = Manifest::parse(sample()).unwrap();
    assert_eq!(m.id(), "issue-viewer");
    assert_eq!(m.version(), "1.0.0");
    assert_eq!(m.source(), &Source::Mcp);
    assert_eq!(m.sha256(), "a".repeat(64));
    assert_eq!(
        m.actions().collect::<Vec<_>>(),
        [Action::GetIssue, Action::SearchDocs]
    );
    let reordered = sample().replace(
        "\"get_issue\", \"search_docs\"",
        "\"search_docs\", \"get_issue\"",
    );
    assert!(Manifest::parse(&reordered).unwrap().eligible(
        USER,
        Action::GetIssue,
        Some(&grant(&m))
    ));
}

#[test]
fn reject_malformed_and_unpinned() {
    for (old, new) in [
        ("issue-viewer", "../other"),
        ("mcp", "remote"),
        ("1.0.0", "1.*"),
        ("1.0.0", "1.00.0"),
        ("1.0.0", "latest"),
        ("aaaa", "ZZZZ"),
        ("aaaa", ""),
        ("\"schema\": 1", "\"schema\": 2"),
        ("{", "{\"id\":\"duplicate\","),
        ("{", "{\"url\":\"x\","),
    ] {
        assert!(
            Manifest::parse(&sample().replace(old, new)).is_err(),
            "{new}"
        );
    }
    let array = format!(
        "[1,\"a\",\"1.0.0\",\"mcp\",\"{}\",[\"issues:read\"],[\"get_issue\"]]",
        "a".repeat(64)
    );
    assert!(Manifest::parse(&array).is_err());
    assert!(Manifest::parse(&format!("{}{space}", sample(), space = " ".repeat(8192))).is_err());
}

#[test]
fn no_writes_unknown_or_duplicate_permissions() {
    for (old, new, error) in [
        ("issues:read", "docs:read", Invalid::Scope),
        ("issues:read", "*", Invalid::Scope),
        ("get_issue", "search_docs", Invalid::Action),
        ("get_issue", "create_issue", Invalid::Action),
        ("get_issue", "get_build", Invalid::Mismatch),
        (
            "\"docs:read\"",
            "\"docs:read\",\"builds:read\"",
            Invalid::Mismatch,
        ),
    ] {
        assert_eq!(Manifest::parse(&sample().replace(old, new)), Err(error));
    }
    let empty = sample()
        .replace("\"issues:read\", \"docs:read\"", "")
        .replace("\"get_issue\", \"search_docs\"", "");
    assert_eq!(Manifest::parse(&empty), Err(Invalid::Mismatch));
}

#[test]
fn deny_cross_boundary_and_invalid_identity() {
    let m = Manifest::parse(sample()).unwrap();
    let mut g = grant(&m);
    for other in [
        Principal {
            tenant: "other",
            ..USER
        },
        Principal {
            project: "other",
            ..USER
        },
        Principal {
            subject: "other",
            ..USER
        },
    ] {
        assert!(!m.eligible(other, Action::GetIssue, Some(&g)));
    }
    for id in ["", "*", " ", "../a"] {
        g.principal.project = id;
        assert!(!m.eligible(g.principal, Action::GetIssue, Some(&g)));
    }
}

#[test]
fn grant_is_per_action_and_required() {
    let m = Manifest::parse(sample()).unwrap();
    let mut g = grant(&m);
    assert!(!m.eligible(USER, Action::GetIssue, None));
    assert!(!m.eligible(USER, Action::SearchDocs, Some(&g)));
    g.enabled = false;
    assert!(!m.eligible(USER, Action::GetIssue, Some(&g)));
    g.enabled = true;
    g.action = Action::GetBuild;
    assert!(!m.eligible(USER, Action::GetBuild, Some(&g)));
}

#[test]
fn deny_drift_after_review() {
    let m = Manifest::parse(sample()).unwrap();
    for (old, new) in [
        ("issue-viewer", "different"),
        ("mcp", "builtin"),
        ("1.0.0", "1.0.1"),
        ("aaaa", "bbbb"),
        ("docs", "builds"),
    ] {
        let changed = sample()
            .replace(old, new)
            .replace("search_builds", "get_build");
        let candidate = Manifest::parse(&changed).unwrap();
        assert!(!candidate.eligible(USER, Action::GetIssue, Some(&grant(&m))));
    }
}
