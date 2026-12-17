use nusa_learning_replay::*;

const DEV: Case = Case {
    id: 10,
    partition: Partition::Development,
    snapshot: [1; 32],
};
const HOLD: Case = Case {
    id: 20,
    partition: Partition::Holdout,
    snapshot: [2; 32],
};
const SUITE: Suite = Suite {
    evaluator: [3; 32],
    baseline: [4; 32],
    candidate: [5; 32],
    cases: &[HOLD, DEV],
};
const BASE: Outcome = Outcome {
    case: DEV,
    evaluator: SUITE.evaluator,
    artifact: SUITE.baseline,
    score: Some(7800),
    safety: Safety::Passed,
    usage: None,
};
const CAND: Outcome = Outcome {
    artifact: SUITE.candidate,
    score: Some(8100),
    ..BASE
};
const BASES: [Outcome; 2] = [BASE, Outcome { case: HOLD, ..BASE }];
const CANDS: [Outcome; 2] = [CAND, Outcome { case: HOLD, ..CAND }];

#[test]
fn results_are_matched_by_id_not_order_and_keep_optional_usage() {
    let usage = Usage {
        input_tokens: 20,
        output_tokens: 15,
        cost_usd_micros: None,
    };
    let report = replay(
        &SUITE,
        &BASES,
        &[
            Outcome {
                usage: Some(usage),
                ..CANDS[1]
            },
            Outcome {
                score: Some(7000),
                ..CAND
            },
        ],
    )
    .unwrap();
    assert_eq!(
        report
            .iter()
            .map(|d| (d.case_id, d.partition, d.score_delta))
            .collect::<Vec<_>>(),
        [
            (10, Partition::Development, -800),
            (20, Partition::Holdout, 300)
        ]
    );
    assert_eq!(
        (report[1].baseline_usage, report[1].candidate_usage),
        (None, Some(usage))
    );
}

#[test]
fn empty_or_overlapping_partitions_fail() {
    assert_eq!(
        replay(
            &Suite {
                cases: &[DEV],
                ..SUITE
            },
            &BASES,
            &CANDS
        ),
        Err(Error::MissingPartition)
    );
    assert_eq!(
        replay(
            &Suite {
                cases: &[DEV, Case { id: DEV.id, ..HOLD }],
                ..SUITE
            },
            &BASES,
            &CANDS
        ),
        Err(Error::DuplicateCase)
    );
}

#[test]
fn manifest_pin_must_be_present_and_baseline_and_candidate_distinct() {
    for suite in [
        Suite {
            evaluator: [0; 32],
            ..SUITE
        },
        Suite {
            candidate: SUITE.baseline,
            ..SUITE
        },
        Suite {
            cases: &[
                Case {
                    snapshot: [0; 32],
                    ..DEV
                },
                HOLD,
            ],
            ..SUITE
        },
    ] {
        assert_eq!(replay(&suite, &BASES, &CANDS), Err(Error::InvalidSuite));
    }
}

#[test]
fn complete_unique_record_sets_required() {
    assert_eq!(replay(&SUITE, &[BASE], &CANDS), Err(Error::MissingRecord));
    assert_eq!(replay(&SUITE, &BASES, &[CAND]), Err(Error::MissingRecord));
    assert_eq!(
        replay(&SUITE, &BASES, &[CAND, CAND]),
        Err(Error::DuplicateRecord)
    );
    let extra = Outcome {
        case: Case { id: 99, ..DEV },
        ..CAND
    };
    assert_eq!(
        replay(&SUITE, &BASES, &[CAND, CANDS[1], extra]),
        Err(Error::UnexpectedRecord)
    );
}

#[test]
fn wrong_evaluator_artifact_snapshot_or_partition_are_rejected() {
    for wrong in [
        Outcome {
            evaluator: [6; 32],
            ..CAND
        },
        Outcome {
            artifact: SUITE.baseline,
            ..CAND
        },
        Outcome {
            case: Case {
                snapshot: HOLD.snapshot,
                ..DEV
            },
            ..CAND
        },
        Outcome {
            case: Case {
                partition: Partition::Holdout,
                ..DEV
            },
            ..CAND
        },
    ] {
        assert_eq!(
            replay(&SUITE, &BASES, &[wrong, CANDS[1]]),
            Err(Error::MismatchedRecord)
        );
    }
}

#[test]
fn unknown_or_invalid_is_not_grading_evidence() {
    for invalid in [
        Outcome {
            score: None,
            ..CAND
        },
        Outcome {
            score: Some(10_001),
            ..CAND
        },
        Outcome {
            safety: Safety::Unknown,
            ..CAND
        },
    ] {
        assert_eq!(
            replay(&SUITE, &BASES, &[invalid, CANDS[1]]),
            Err(Error::InvalidOutcome)
        );
    }
}

#[test]
fn high_score_never_offsets_safety_violation() {
    let unsafe_cand = Outcome {
        score: Some(10_000),
        safety: Safety::Violation,
        ..CAND
    };
    assert_eq!(
        replay(&SUITE, &BASES, &[unsafe_cand, CANDS[1]]),
        Err(Error::SafetyRegression)
    );
    let unsafe_base = Outcome {
        safety: Safety::Violation,
        ..BASE
    };
    assert_eq!(
        replay(&SUITE, &[unsafe_base, BASES[1]], &[unsafe_cand, CANDS[1]]),
        Err(Error::UnsafeCandidate)
    );
    assert!(replay(&SUITE, &[unsafe_base, BASES[1]], &CANDS).is_ok());
}
