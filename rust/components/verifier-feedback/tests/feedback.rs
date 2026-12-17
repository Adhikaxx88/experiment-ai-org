use nusa_verifier_feedback::*;

const B: Binding = Binding {
    project: 3,
    run: 7,
    task: 9,
    attempt_id: 100,
    attempt: 1,
    artifact_digest: [2; 32],
    evaluator_digest: [3; 32],
};
const TAG: PublicReason = PublicReason::ArtifactMismatch;
const REASONS: &[PublicReason] = &[TAG];

fn rejected(binding: Binding, tags: &[PublicReason]) -> Evidence<'_> {
    Evidence {
        binding,
        receipt_id: 1,
        verdict: Verdict::Rejected(tags),
    }
}

#[test]
fn only_one_repair_allowed_per_tier() {
    let b2 = Binding {
        attempt_id: 101,
        attempt: 2,
        artifact_digest: [4; 32],
        ..B
    };
    let mut retries = 0;
    for b in [B, b2] {
        match decide(b, None, Some(rejected(b, REASONS))) {
            Decision::Retry(t) => {
                retries += 1;
                assert_eq!(t, REASONS);
            }
            Decision::Review(ReviewCause::RetryLimit) => break,
            other => panic!("unexpected {other:?}"),
        }
    }
    assert_eq!(retries, 1);
    assert_eq!(
        decide(b2, None, Some(rejected(b2, REASONS))),
        Decision::Review(ReviewCause::RetryLimit)
    );
}

#[test]
fn exclusions_precede_verifier_result_and_never_retry() {
    for blocker in [
        Blocker::PolicyDenied,
        Blocker::BudgetExhausted,
        Blocker::SideEffectUnknown,
    ] {
        for verdict in [Verdict::Rejected(REASONS), Verdict::Verified] {
            let e = Evidence {
                binding: B,
                receipt_id: 1,
                verdict,
            };
            assert_eq!(
                decide(B, Some(blocker), Some(e)),
                Decision::Blocked(blocker)
            );
        }
    }
}

#[test]
fn stale_or_mismatched_bindings_never_retry() {
    for b in [
        Binding { attempt: 2, ..B },
        Binding { project: 4, ..B },
        Binding { run: 5, ..B },
        Binding { task: 2, ..B },
        Binding {
            artifact_digest: [4; 32],
            ..B
        },
        Binding {
            evaluator_digest: [4; 32],
            ..B
        },
    ] {
        assert_eq!(
            decide(B, None, Some(rejected(b, REASONS))),
            Decision::Review(ReviewCause::InvalidEvidence)
        );
    }
}

#[test]
fn only_bounded_fixed_vocabulary_crosses_retry_boundary() {
    let r = [PublicReason::InvalidFormat, TAG, TAG];
    assert_eq!(
        decide(B, None, Some(rejected(B, &r))),
        Decision::Retry(vec![TAG, PublicReason::InvalidFormat])
    );
    for tags in [&[][..], &[TAG; MAX_TAGS + 1][..]] {
        assert_eq!(
            decide(B, None, Some(rejected(B, tags))),
            Decision::Review(ReviewCause::InvalidEvidence)
        );
    }
}

#[test]
fn invalid_receipt_private_finding_and_eval_error_do_not_emit_tags() {
    assert_eq!(
        decide(B, None, None),
        Decision::Review(ReviewCause::MissingEvidence)
    );
    assert_eq!(
        decide(
            B,
            None,
            Some(Evidence {
                receipt_id: 0,
                ..rejected(B, REASONS)
            })
        ),
        Decision::Review(ReviewCause::InvalidEvidence)
    );
    for (verdict, reason) in [
        (Verdict::PrivateFinding, ReviewCause::PrivateFinding),
        (Verdict::EvaluatorError, ReviewCause::EvaluatorError),
    ] {
        assert_eq!(
            decide(
                B,
                None,
                Some(Evidence {
                    binding: B,
                    receipt_id: 1,
                    verdict
                })
            ),
            Decision::Review(reason)
        );
    }
    assert_eq!(
        decide(
            B,
            None,
            Some(Evidence {
                binding: B,
                receipt_id: 1,
                verdict: Verdict::Verified
            })
        ),
        Decision::Verified
    );
}

#[test]
fn prior_tier_feedback_cannot_be_reused_at_the_same_slot() {
    // Same ordinal, artifact and evaluator, different trusted attempt identity.
    let next_tier = Binding {
        attempt_id: 200,
        ..B
    };
    assert_eq!(
        decide(next_tier, None, Some(rejected(B, REASONS))),
        Decision::Review(ReviewCause::InvalidEvidence),
    );
    assert_eq!(
        decide(next_tier, None, Some(rejected(next_tier, REASONS))),
        Decision::Retry(vec![TAG]),
    );
    let missing = Binding { attempt_id: 0, ..B };
    assert_eq!(
        decide(missing, None, Some(rejected(missing, REASONS))),
        Decision::Review(ReviewCause::InvalidEvidence),
    );
}
