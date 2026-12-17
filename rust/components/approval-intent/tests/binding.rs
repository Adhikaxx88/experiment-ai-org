use nusa_approval_intent::{Execution, Mismatch, Purchase, Record, Status, compare};

fn record() -> Record<'static> {
    Record {
        purchase: Purchase {
            tenant: "tenant-a",
            project: "project-a",
            run: "run-1",
            action_id: "order-1",
            agent: "buyer",
            approver: "owner",
            tool: "store.approved.simulation",
            operation: "create_order",
            recipient: "supplier-a",
            usd_cents: 80000,
            canonical_payload: br#"{"color":"black","item":"chair","qty":20,"refs":["a","b"]}"#,
            policy_revision: 7,
            registry_revision: 3,
            approval_revision: 2,
        },
        status: Status::Approved,
        approved_at: 100,
        expires_at: 200,
    }
}

#[test]
fn only_the_exact_snapshot_inside_the_window_matches() {
    let r = record();
    for t in [100, 199] {
        assert_eq!(
            compare(Some(&r), &r.purchase, Execution::NotStarted, t),
            Ok(())
        );
    }
    for t in [0, 99, 200, u64::MAX] {
        assert_eq!(
            compare(Some(&r), &r.purchase, Execution::NotStarted, t),
            Err(Mismatch::InvalidTime)
        );
    }
    for invalid in [
        Record {
            approved_at: 0,
            ..r
        },
        Record {
            expires_at: 100,
            ..r
        },
        Record {
            expires_at: 99,
            ..r
        },
    ] {
        assert_eq!(
            compare(Some(&invalid), &r.purchase, Execution::NotStarted, 100),
            Err(Mismatch::InvalidTime)
        );
    }
}

#[test]
fn every_change_breaks_binding() {
    let r = record();
    let p = r.purchase;
    for (index, changed) in [
        Purchase {
            tenant: "tenant-b",
            ..p
        },
        Purchase {
            project: "project-b",
            ..p
        },
        Purchase { run: "run-2", ..p },
        Purchase {
            action_id: "order-2",
            ..p
        },
        Purchase {
            agent: "buyer-2",
            ..p
        },
        Purchase {
            approver: "owner-2",
            ..p
        },
        Purchase {
            tool: "store.other",
            ..p
        },
        Purchase {
            operation: "cancel_order",
            ..p
        },
        Purchase {
            recipient: "supplier-b",
            ..p
        },
        Purchase {
            usd_cents: 80100,
            ..p
        },
        Purchase {
            usd_cents: 80001,
            ..p
        },
        Purchase {
            policy_revision: 8,
            ..p
        },
        Purchase {
            registry_revision: 4,
            ..p
        },
        Purchase {
            approval_revision: 3,
            ..p
        },
        Purchase {
            canonical_payload: br#"{"color":"black","item":"chair","qty":21,"refs":["a","b"]}"#,
            ..p
        },
        Purchase {
            canonical_payload: br#"{"color":"black","item":"chair","qty":20,"refs":["b","a"]}"#,
            ..p
        },
    ]
    .into_iter()
    .enumerate()
    {
        assert_eq!(
            compare(Some(&r), &changed, Execution::NotStarted, 150),
            Err(Mismatch::Changed),
            "case {index}"
        );
    }
}

#[test]
fn reject_missing_or_inactive_approval() {
    let r = record();
    assert_eq!(
        compare(None, &r.purchase, Execution::NotStarted, 150),
        Err(Mismatch::Missing)
    );
    for status in [
        Status::Denied,
        Status::Pending,
        Status::Expired,
        Status::Revoked,
        Status::Unknown,
    ] {
        assert_eq!(
            compare(
                Some(&Record { status, ..r }),
                &r.purchase,
                Execution::NotStarted,
                150
            ),
            Err(Mismatch::NotApproved)
        );
    }
}

#[test]
fn incomplete_data_on_both_sides_is_not_a_match() {
    let r = record();
    let p = r.purchase;
    for purchase in [
        Purchase { tenant: "", ..p },
        Purchase {
            project: "x\ny",
            ..p
        },
        Purchase {
            approver: p.agent,
            ..p
        },
        Purchase {
            recipient: " supplier-a",
            ..p
        },
        Purchase {
            canonical_payload: b" ",
            ..p
        },
        Purchase {
            canonical_payload: b"",
            ..p
        },
        Purchase {
            registry_revision: 0,
            ..p
        },
        Purchase {
            approval_revision: 0,
            ..p
        },
        Purchase {
            policy_revision: 0,
            ..p
        },
        Purchase { usd_cents: 0, ..p },
    ] {
        assert_eq!(
            compare(
                Some(&Record { purchase, ..r }),
                &purchase,
                Execution::NotStarted,
                150
            ),
            Err(Mismatch::Incomplete)
        );
    }
}

#[test]
fn started_or_uncertain_dispatch_cannot_be_retried() {
    let r = record();
    for state in [Execution::Started, Execution::Completed] {
        assert_eq!(
            compare(Some(&r), &r.purchase, state, 150),
            Err(Mismatch::AlreadyStarted)
        );
    }
    assert_eq!(
        compare(Some(&r), &r.purchase, Execution::Unknown, 150),
        Err(Mismatch::Reconcile)
    );
    assert_eq!(
        compare(None, &r.purchase, Execution::Unknown, 150),
        Err(Mismatch::Reconcile)
    );
}
