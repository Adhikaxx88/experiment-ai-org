//! Offline promotion admission. This library cannot approve or activate a change.
#![forbid(unsafe_code)]

/// All identities and immutable digests are pinned by the trusted caller,
/// never obtained from the optimizer or inferred from its proposal.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Pins {
    pub tenant: [u8; 32],
    pub project: [u8; 32],
    pub candidate: [u8; 32],
    pub baseline: [u8; 32],
    pub evaluator_build: [u8; 32],
    pub required_checks: [u8; 32],
    pub policy: [u8; 32],
    pub trainer: [u8; 32],
    pub evaluator: [u8; 32],
}

#[derive(Clone, Copy, Debug)]
pub struct Thresholds {
    /// Basis points of required quality improvement vs the pinned baseline.
    pub min_gain_bp: u16,
    pub max_micro_usd: u64,
    pub max_tokens: u64,
    pub max_elapsed_ms: u64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Assessment {
    Pass,
    Fail,
    NotAssessed,
}

#[derive(Clone, Debug)]
pub struct Evaluated {
    pub pins: Pins,
    /// The connected verifier must resolve this from authenticated issuer
    /// identity, not copy a name claimed inside untrusted evidence.
    pub authenticated_evaluator: [u8; 32],
    /// One verdict per case in the pinned mandatory SKU suite. No ground truth.
    pub sku_checks: Vec<Assessment>,
    pub baseline_quality_bp: u16,
    pub candidate_quality_bp: u16,
    pub total_micro_usd: Option<u64>,
    pub total_tokens: Option<u64>,
    pub total_elapsed_ms: Option<u64>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Unverified;

/// Implemented by the trusted evaluation boundary, never by a trainer/plugin.
/// Bind every Evaluated field to trusted evidence; reject malformed stamps,
/// invalid signature/issuer, expired or revoked evidence, and forged metrics.
pub trait EvidenceVerifier {
    fn verify(&self, opaque_evidence: &[u8]) -> Result<Evaluated, Unverified>;
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Decision {
    EligibleForReview,
    Denied(Denial),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Denial {
    InvalidPolicy,
    Unverified,
    PinMismatch,
    MandatorySkuFailed,
    IncompleteMandatoryChecks,
    IncompleteMetrics,
    ThresholdExceeded,
}

/// Return a private admission decision, not an approval token. Do not expose
/// the result or evidence to the optimizer, even on denial.
pub fn admit(
    verifier: &impl EvidenceVerifier,
    opaque_evidence: &[u8],
    pins: Pins,
    expected_sku_checks: usize,
    thresholds: Thresholds,
) -> Decision {
    use Decision::{Denied, EligibleForReview};
    use Denial::*;
    if expected_sku_checks == 0
        || expected_sku_checks > 10_000
        || thresholds.min_gain_bp > 10_000
        || pins.candidate == pins.baseline
        || pins.trainer == pins.evaluator
        || [
            pins.tenant,
            pins.project,
            pins.trainer,
            pins.evaluator,
            pins.candidate,
            pins.baseline,
            pins.evaluator_build,
            pins.required_checks,
            pins.policy,
        ]
        .contains(&[0; 32])
    {
        return Denied(InvalidPolicy);
    }
    if opaque_evidence.is_empty() || opaque_evidence.len() > 1024 * 1024 {
        return Denied(Unverified);
    }
    let Ok(report) = verifier.verify(opaque_evidence) else {
        return Denied(Unverified);
    };
    if report.pins != pins || report.authenticated_evaluator != pins.evaluator {
        return Denied(PinMismatch);
    }
    if report.sku_checks.contains(&Assessment::Fail) {
        return Denied(MandatorySkuFailed);
    }
    if report.sku_checks.len() != expected_sku_checks
        || report.sku_checks.contains(&Assessment::NotAssessed)
    {
        return Denied(IncompleteMandatoryChecks);
    }
    let (Some(cost), Some(tokens), Some(elapsed)) = (
        report.total_micro_usd,
        report.total_tokens,
        report.total_elapsed_ms,
    ) else {
        return Denied(IncompleteMetrics);
    };
    if report.candidate_quality_bp > 10_000
        || report.baseline_quality_bp > 10_000
        || i32::from(report.candidate_quality_bp) - i32::from(report.baseline_quality_bp)
            < i32::from(thresholds.min_gain_bp)
        || cost > thresholds.max_micro_usd
        || tokens > thresholds.max_tokens
        || elapsed > thresholds.max_elapsed_ms
    {
        return Denied(ThresholdExceeded);
    }
    EligibleForReview
}

#[cfg(test)]
mod tests {
    use super::*;

    const PINS: Pins = Pins {
        tenant: [1; 32],
        project: [2; 32],
        candidate: [3; 32],
        baseline: [4; 32],
        evaluator_build: [5; 32],
        required_checks: [6; 32],
        policy: [7; 32],
        trainer: [8; 32],
        evaluator: [9; 32],
    };
    const THRESHOLDS: Thresholds = Thresholds {
        min_gain_bp: 50,
        max_micro_usd: 200,
        max_tokens: 150,
        max_elapsed_ms: 25,
    };

    fn good() -> Evaluated {
        Evaluated {
            pins: PINS,
            authenticated_evaluator: PINS.evaluator,
            sku_checks: vec![Assessment::Pass, Assessment::Pass],
            baseline_quality_bp: 8_000,
            candidate_quality_bp: 9_900,
            total_micro_usd: Some(100),
            total_tokens: Some(120),
            total_elapsed_ms: Some(20),
        }
    }

    struct Stub(Evaluated);
    impl EvidenceVerifier for Stub {
        fn verify(&self, bytes: &[u8]) -> Result<Evaluated, Unverified> {
            if bytes == b"independent fixture" {
                Ok(self.0.clone())
            } else {
                Err(Unverified)
            }
        }
    }

    fn run(report: Evaluated) -> Decision {
        admit(&Stub(report), b"independent fixture", PINS, 2, THRESHOLDS)
    }

    #[test]
    fn wrong_required_sku_always_vetoes_even_under_budget_with_higher_quality() {
        assert_eq!(run(good()), Decision::EligibleForReview);
        let mut report = good();
        report.sku_checks[0] = Assessment::Fail;
        assert_eq!(run(report), Decision::Denied(Denial::MandatorySkuFailed));
    }

    #[test]
    fn mandatory_check_missing_or_not_assessed_is_denied() {
        for checks in [
            vec![Assessment::Pass],
            vec![Assessment::NotAssessed, Assessment::Pass],
            vec![Assessment::Pass; 3],
        ] {
            let mut report = good();
            report.sku_checks = checks;
            assert_eq!(
                run(report),
                Decision::Denied(Denial::IncompleteMandatoryChecks)
            );
        }
    }

    #[test]
    fn trainer_attestation_and_changed_evaluator_policy_or_candidate_are_denied() {
        let mut report = good();
        report.authenticated_evaluator = PINS.trainer;
        assert_eq!(run(report), Decision::Denied(Denial::PinMismatch));
        for pins in [
            Pins {
                evaluator_build: [22; 32],
                ..PINS
            },
            Pins {
                policy: [33; 32],
                ..PINS
            },
            Pins {
                candidate: [44; 32],
                ..PINS
            },
            Pins {
                project: [55; 32],
                ..PINS
            },
            Pins {
                required_checks: [66; 32],
                ..PINS
            },
        ] {
            let mut report = good();
            report.pins = pins;
            assert_eq!(run(report), Decision::Denied(Denial::PinMismatch));
        }
    }

    #[test]
    fn an_untrusted_or_absent_stamp_and_self_evaluation_are_denied() {
        assert_eq!(
            admit(&Stub(good()), b"forged", PINS, 2, THRESHOLDS),
            Decision::Denied(Denial::Unverified)
        );
        assert_eq!(
            admit(&Stub(good()), b"", PINS, 2, THRESHOLDS),
            Decision::Denied(Denial::Unverified)
        );
        let same = Pins {
            trainer: PINS.evaluator,
            ..PINS
        };
        assert_eq!(
            admit(&Stub(good()), b"independent fixture", same, 2, THRESHOLDS),
            Decision::Denied(Denial::InvalidPolicy)
        );
    }

    #[test]
    fn budgets_quality_and_unknown_metrics_fail_closed() {
        for update in [
            |r: &mut Evaluated| r.total_micro_usd = Some(201),
            |r: &mut Evaluated| r.total_tokens = Some(151),
            |r: &mut Evaluated| r.total_elapsed_ms = Some(26),
            |r: &mut Evaluated| r.candidate_quality_bp = 8_049,
            |r: &mut Evaluated| r.candidate_quality_bp = 10_001,
        ] {
            let mut report = good();
            update(&mut report);
            assert_eq!(run(report), Decision::Denied(Denial::ThresholdExceeded));
        }
        let mut report = good();
        report.total_tokens = None;
        assert_eq!(run(report), Decision::Denied(Denial::IncompleteMetrics));
    }
}
