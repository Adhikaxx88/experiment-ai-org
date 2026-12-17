use nusa_plugin_catalog::{Action::*, Grant, Manifest, Principal};
use nusa_plugin_lifecycle::{Error, Intent, Pool};
use std::{cell::Cell, time::Duration};

const A: Principal<'static> = Principal {
    tenant: "org",
    project: "a",
    subject: "analyst",
};
const B: Principal<'static> = Principal { project: "b", ..A };
const TTL: Duration = Duration::from_secs(5);

fn manifest(digit: &str) -> Manifest {
    Manifest::parse(&format!(r#"{{"schema":1,"id":"issues","version":"1.0.0","source":"mcp","sha256":"{}","actions":["get_issue","search_docs"],"scopes":["issues:read","docs:read"]}}"#,digit.repeat(64))).unwrap()
}

fn grant<'a>(m: &'a Manifest, principal: Principal<'static>) -> Grant<'a> {
    Grant {
        principal,
        reviewed: m,
        action: GetIssue,
        enabled: true,
    }
}

#[test]
fn discovery_and_disabled_grants_never_start() {
    let m = manifest("a");
    for grants in [
        vec![],
        vec![Grant {
            enabled: false,
            ..grant(&m, A)
        }],
    ] {
        let mut p = Pool::new(grants, 1.try_into().unwrap(), TTL, || Duration::ZERO);
        for _ in 0..1000 {
            assert_eq!(p.acquire(A, &m, GetIssue).unwrap_err(), Error::Denied);
        }
        assert_eq!(p.occupied(), 0);
    }
}

#[test]
fn exact_principal_manifest_and_action_required() {
    let m = manifest("a");
    let mut p = Pool::new(vec![grant(&m, A)], 1.try_into().unwrap(), TTL, || {
        Duration::ZERO
    });
    for other in [
        B,
        Principal {
            tenant: "org2",
            ..A
        },
        Principal {
            subject: "guest",
            ..A
        },
    ] {
        assert_eq!(p.acquire(other, &m, GetIssue).unwrap_err(), Error::Denied);
    }
    assert_eq!(
        p.acquire(A, &manifest("b"), GetIssue).unwrap_err(),
        Error::Denied
    );
    assert_eq!(p.acquire(A, &m, SearchDocs).unwrap_err(), Error::Denied);
    assert_eq!(p.occupied(), 0);
}

#[test]
fn fake_supervisor_coalesces_before_ack_and_reuses_until_last_release() {
    let m = manifest("a");
    let clock = Cell::new(Duration::ZERO);
    let mut p = Pool::new(vec![grant(&m, A)], 1.try_into().unwrap(), TTL, || {
        clock.get()
    });
    let first = p.acquire(A, &m, GetIssue).unwrap();
    let second = p.acquire(A, &m, GetIssue).unwrap();
    assert_eq!(first.intent(), &Intent::Start);
    assert_eq!(second.intent(), &Intent::JoinStarting);
    assert!(first.runtime().same(second.runtime()));
    assert!(!p.ready(&second));
    p.started(first.runtime()).unwrap();
    assert!(p.ready(&second));
    p.release(first).unwrap();
    clock.set(TTL);
    assert!(p.reap(1).is_empty());
    p.release(second).unwrap();
    clock.set(TTL * 2 - Duration::from_nanos(1));
    assert!(p.reap(1).is_empty());
    let again = p.acquire(A, &m, GetIssue).unwrap();
    assert_eq!(again.intent(), &Intent::Reuse);
    p.release(again).unwrap();
    clock.set(TTL * 2);
    assert!(p.reap(1).is_empty());
    clock.set(TTL * 3);
    assert_eq!(p.reap(1).len(), 1);
    assert_eq!(p.acquire(A, &m, GetIssue).unwrap_err(), Error::Stopping);
}

#[test]
fn revoke_invalidates_live_lease_but_does_not_free_slot_before_ack() {
    let m = manifest("a");
    let mut p = Pool::new(
        vec![grant(&m, A), grant(&m, A), grant(&m, B)],
        1.try_into().unwrap(),
        TTL,
        || Duration::ZERO,
    );
    let a = p.acquire(A, &m, GetIssue).unwrap();
    p.started(a.runtime()).unwrap();
    assert_eq!(p.acquire(B, &m, GetIssue).unwrap_err(), Error::Full);
    let stop = p.revoke(A, &m, GetIssue).unwrap();
    assert!(!p.ready(&a));
    assert_eq!(p.acquire(A, &m, GetIssue).unwrap_err(), Error::Denied);
    assert_eq!(p.acquire(B, &m, GetIssue).unwrap_err(), Error::Full);
    assert_eq!(p.release(a), Err(Error::Stale));
    p.exited(&stop).unwrap();
    let b = p.acquire(B, &m, GetIssue).unwrap();
    assert!(!stop.same(b.runtime()));
    assert_eq!(p.exited(&stop), Err(Error::Stale));
    assert_eq!(p.acquire(A, &m, GetIssue).unwrap_err(), Error::Denied);
    p.release(b).unwrap();
}

#[test]
fn revoke_during_start_cannot_be_undone_by_late_ack() {
    let m = manifest("a");
    let mut p = Pool::new(
        vec![grant(&m, A), grant(&m, B)],
        2.try_into().unwrap(),
        TTL,
        || Duration::ZERO,
    );
    let a = p.acquire(A, &m, GetIssue).unwrap();
    let b = p.acquire(B, &m, GetIssue).unwrap();
    let stop = p.revoke(A, &m, GetIssue).unwrap();
    assert!(!stop.same(b.runtime()));
    assert_eq!(p.started(a.runtime()), Err(Error::Stale));
    p.started(b.runtime()).unwrap();
    assert!(p.ready(&b));
    p.release(b).unwrap();
}

#[test]
fn failed_start_cannot_release_replacement_generation() {
    let m = manifest("a");
    let mut p = Pool::new(
        vec![grant(&m, A)],
        1.try_into().unwrap(),
        Duration::ZERO,
        || Duration::ZERO,
    );
    let a = p.acquire(A, &m, GetIssue).unwrap();
    p.exited(a.runtime()).unwrap();
    let replacement = p.acquire(A, &m, GetIssue).unwrap();
    assert_eq!(p.release(a), Err(Error::Stale));
    assert!(p.reap(1).is_empty());
    p.release(replacement).unwrap();
    assert_eq!(p.reap(1).len(), 1);
}

#[test]
fn cleanup_bounded_and_lost_stop_signals_recoverable() {
    let m = manifest("a");
    let clock = Cell::new(TTL);
    let mut p = Pool::new(
        vec![grant(&m, A), grant(&m, B)],
        2.try_into().unwrap(),
        TTL,
        || clock.get(),
    );
    for caller in [A, B] {
        let a = p.acquire(caller, &m, GetIssue).unwrap();
        p.started(a.runtime()).unwrap();
        p.release(a).unwrap();
    }
    clock.set(Duration::ZERO);
    assert!(p.reap(2).is_empty());
    clock.set(TTL * 2);
    assert!(p.reap(0).is_empty());
    assert_eq!(p.reap(1).len(), 1);
    assert_eq!(p.reap(1).len(), 1);
    assert!(p.reap(1).is_empty());
    let pending: Vec<_> = p.pending_stops().cloned().collect();
    assert_eq!(pending.len(), 2);
    for signal in pending {
        p.exited(&signal).unwrap();
    }
    assert_eq!(p.occupied(), 0);
}
