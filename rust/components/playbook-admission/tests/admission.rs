use nusa_playbook_admission::*;
use std::num::NonZeroU64;

fn id(value: &str) -> Id<'_> {
    Id::parse(value).unwrap()
}
fn n(value: u64) -> NonZeroU64 {
    NonZeroU64::new(value).unwrap()
}

fn fixture() -> (
    Revision<'static>,
    Candidate<'static>,
    Proof<'static>,
    Review<'static>,
) {
    let edition = Revision {
        scope: Scope {
            project: id("project-a"),
            domain: id("accounting"),
        },
        playbook: id("invoices"),
        revision: n(8),
    };
    let evaluation = id("eval-1");
    (
        edition,
        Candidate {
            edition,
            safety: Safety::ReadOnlyAdvisory,
            evaluation,
            expires_at: n(110),
            revoked: false,
        },
        Proof {
            edition,
            id: evaluation,
            outcome: Outcome::PassedRequiredChecks,
            expires_at: n(115),
            revoked: false,
        },
        Review {
            edition,
            evaluation,
            verdict: Verdict::Approved,
            expires_at: n(120),
            revoked: false,
        },
    )
}

#[test]
fn exact_reviewed_revision_is_only_eligible_until_expiry() {
    let (e, c, p, r) = fixture();
    assert_eq!(eligible(e, &c, Some(&p), Some(&r), 109), Ok(()));
    assert_eq!(
        eligible(e, &c, Some(&p), Some(&r), 110),
        Err(Block::CandidateInactive)
    );
    assert_eq!(
        eligible(e, &c, Some(&p), Some(&r), 0),
        Err(Block::InvalidClock)
    );
}

#[test]
fn exact_scope_and_revision_required() {
    let (e, c, p, r) = fixture();
    for other in [
        Revision {
            scope: Scope {
                project: id("project-b"),
                ..e.scope
            },
            ..e
        },
        Revision {
            scope: Scope {
                domain: id("sales"),
                ..e.scope
            },
            ..e
        },
        Revision {
            playbook: id("expenses"),
            ..e
        },
        Revision {
            revision: n(9),
            ..e
        },
    ] {
        assert_eq!(
            eligible(other, &c, Some(&p), Some(&r), 100),
            Err(Block::WrongEdition)
        );
        assert_eq!(
            eligible(
                e,
                &c,
                Some(&Proof {
                    edition: other,
                    ..p
                }),
                Some(&r),
                100
            ),
            Err(Block::ProofInvalid)
        );
        assert_eq!(
            eligible(
                e,
                &c,
                Some(&p),
                Some(&Review {
                    edition: other,
                    ..r
                }),
                100
            ),
            Err(Block::ReviewInvalid)
        );
    }
}

#[test]
fn safety_and_lifecycle_fail_closed() {
    let (e, c, p, r) = fixture();
    for safety in [Safety::EffectfulOrPrivileged, Safety::Unknown] {
        assert_eq!(
            eligible(e, &Candidate { safety, ..c }, Some(&p), Some(&r), 100),
            Err(Block::Unsafe)
        );
    }
    assert_eq!(
        eligible(
            e,
            &Candidate { revoked: true, ..c },
            Some(&p),
            Some(&r),
            100
        ),
        Err(Block::CandidateInactive)
    );
}

#[test]
fn proof_must_be_known_positive_and_current() {
    let (e, c, p, r) = fixture();
    assert_eq!(
        eligible(e, &c, None, Some(&r), 100),
        Err(Block::ProofMissing)
    );
    for proof in [
        Proof {
            id: id("eval-2"),
            ..p
        },
        Proof {
            outcome: Outcome::Failed,
            ..p
        },
        Proof {
            outcome: Outcome::Inconclusive,
            ..p
        },
        Proof { revoked: true, ..p },
        Proof {
            expires_at: n(100),
            ..p
        },
    ] {
        assert_eq!(
            eligible(e, &c, Some(&proof), Some(&r), 100),
            Err(Block::ProofInvalid)
        );
    }
}

#[test]
fn review_must_be_current_and_bind_exact_evidence() {
    let (e, c, p, r) = fixture();
    assert_eq!(
        eligible(e, &c, Some(&p), None, 100),
        Err(Block::ReviewMissing)
    );
    for review in [
        Review {
            evaluation: id("eval-2"),
            ..r
        },
        Review {
            verdict: Verdict::Pending,
            ..r
        },
        Review {
            verdict: Verdict::Rejected,
            ..r
        },
        Review { revoked: true, ..r },
        Review {
            expires_at: n(100),
            ..r
        },
    ] {
        assert_eq!(
            eligible(e, &c, Some(&p), Some(&review), 100),
            Err(Block::ReviewInvalid)
        );
    }
}

#[test]
fn id_parser_rejects_noncanonical_text() {
    for bad in [
        "",
        "-x",
        "x-",
        "abc DEF",
        "scope/other",
        "a\nb",
        "é",
        "HTTP",
    ] {
        assert_eq!(Id::parse(bad), None);
    }
    assert_eq!(Id::parse(&"a".repeat(65)), None);
}
