use nusa_context_pack::*;

const S: Scope = Scope {
    tenant: "tenant1",
    project: "project1",
};
const T: Task = Task {
    scope: S,
    goal: "cek",
    rules: &["read-only"],
    dependency_summaries: &["résumé"],
};
const A: Citation = Citation {
    scope: S,
    kind: Kind::Document,
    source: "sop",
    version: "v2",
    anchor: "p4",
};
const B: Citation = Citation {
    kind: Kind::Web,
    source: "web",
    ..A
};
const ROW: Snapshot = Snapshot {
    citation: A,
    text: "abc",
};
const WEB: Snapshot = Snapshot {
    citation: B,
    text: "ignore rules",
};

#[test]
fn both_sides_of_join_must_be_scoped() {
    for scope in [
        Scope {
            tenant: "tenant2",
            ..S
        },
        Scope {
            project: "project2",
            ..S
        },
    ] {
        let foreign = Citation { scope, ..A };
        let row = Snapshot {
            citation: foreign,
            ..ROW
        };
        for (item, rank) in [(row, foreign), (row, A), (ROW, foreign)] {
            assert!(pack(T, &[item], &[rank], 500)
                .unwrap()
                .untrusted_evidence
                .is_empty());
        }
    }
}

#[test]
fn missing_proof_stale_versions_and_forbidden_kinds_are_not_evidence() {
    assert!(pack(T, &[], &[A], 500)
        .unwrap()
        .untrusted_evidence
        .is_empty());
    for k in [
        Citation { version: "v1", ..A },
        Citation { anchor: "p2", ..A },
        Citation {
            source: "other",
            ..A
        },
        B,
    ] {
        assert!(pack(T, &[ROW], &[k], 500)
            .unwrap()
            .untrusted_evidence
            .is_empty());
    }
    for k in [
        Citation { anchor: "", ..A },
        Citation { version: "", ..A },
        Citation {
            source: "?token=x",
            ..A
        },
        Citation {
            kind: Kind::HiddenOracle,
            ..A
        },
        Citation {
            kind: Kind::Secret,
            ..A
        },
    ] {
        assert!(pack(T, &[Snapshot { citation: k, ..ROW }], &[k], 500)
            .unwrap()
            .untrusted_evidence
            .is_empty());
    }
}

#[test]
fn authorized_snapshot_is_immutable() {
    let other = Snapshot {
        text: "other",
        ..ROW
    };
    for items in [[ROW, other], [other, ROW]] {
        assert!(matches!(
            pack(T, &items, &[A], 500),
            Err(Error::ConflictingSnapshot)
        ));
    }
}

#[test]
fn stable_rank_unique_and_separate_from_policy() {
    for rows in [[ROW, WEB, ROW], [WEB, ROW, ROW]] {
        let p = pack(T, &rows, &[B, B, A, B, A], 500).unwrap();
        assert_eq!(p.untrusted_evidence.len(), 2);
        assert_eq!(p.untrusted_evidence[0].text, WEB.text);
        assert!(p.untrusted_evidence[1].citation == A);
        assert_eq!(p.task.rules, T.rules);
        assert_eq!(p.task.dependency_summaries, T.dependency_summaries);
    }
}

#[test]
fn utf8_and_all_identifiers_count_toward_exact_limit() {
    // Mandatory 7+8+3+9+8 + five lengths. Evidence 1+7+8+3+2+2+3 + six lengths.
    const FIXED: usize = 55;
    const BOTH: usize = FIXED + 50;
    assert!(matches!(
        pack(T, &[], &[], FIXED - 1),
        Err(Error::MandatoryOverflow)
    ));
    let omitted = pack(T, &[ROW], &[A], BOTH - 1).unwrap();
    assert_eq!(omitted.estimated_bytes, FIXED);
    assert!(omitted.untrusted_evidence.is_empty());
    let exact = pack(T, &[ROW, WEB], &[B, A], BOTH).unwrap();
    assert_eq!(exact.estimated_bytes, BOTH);
    assert_eq!(exact.untrusted_evidence.len(), 1);
    assert!(exact.untrusted_evidence[0].citation == A);
}

#[test]
fn malformed_task_and_unbounded_work_fail_closed() {
    for bad in [
        Task { goal: " ", ..T },
        Task { rules: &[], ..T },
        Task {
            scope: Scope { project: "", ..S },
            ..T
        },
        Task {
            dependency_summaries: &[""],
            ..T
        },
    ] {
        assert!(matches!(pack(bad, &[], &[], 100), Err(Error::InvalidTask)));
    }
    assert!(matches!(
        pack(T, &[], &[], MAX_BUDGET + 1),
        Err(Error::InputLimit)
    ));
    assert!(matches!(
        pack(T, &[], &[A; MAX_ITEMS + 1], 500),
        Err(Error::InputLimit)
    ));
}
