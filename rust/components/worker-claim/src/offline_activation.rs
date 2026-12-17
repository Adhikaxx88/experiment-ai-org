//! Opt-in client for the retained Go OfflineActivation binding.
use crate::receipt_status::{ReceiptError, ReceiptStatus, ReceiptTransport};
use crate::{BrokerState, Claim, Destination, Error, Outcome, json_object, uuid};
use serde::Deserialize;
use serde_json::json;

const MAX_REPLY: usize = 4_096;

pub struct OfflineActivation<'a, T> {
    claim: Claim<'a, T>,
    prepare_open: bool,
    prepared_task: Option<String>,
    may_advance: bool,
}

#[derive(Debug, PartialEq, Eq)]
pub enum ActivationError {
    RecoveryOnly,
    Unavailable,
    PrepareUnknown,
    InvalidBinding,
    NotAuthorizedToAdvance,
    Advance(Error),
    Proof(ReceiptError),
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct PrepareReply {
    state: PrepareState,
    task_id: String,
    action_id: String,
}

#[derive(Deserialize)]
enum PrepareState {
    #[serde(rename = "PREPARED")]
    Prepared,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Assignment {
    state: AssignmentState,
    run_id: String,
    #[serde(default, deserialize_with = "optional_task")]
    task_id: Option<String>,
}

fn optional_task<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<String>, D::Error> {
    String::deserialize(d).map(Some)
}

#[derive(Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
enum AssignmentState {
    Prepared,
    NotPrepared,
}

impl<'a, T: ReceiptTransport> Claim<'a, T> {
    /// Consumes the claim; opt-in mode leaves the legacy runtime unchanged.
    /// Prior use of this claim cannot reopen the prepare path.
    pub fn into_offline_activation(self) -> OfflineActivation<'a, T> {
        let prepare_open =
            !self.is_recovery_only() && !self.blocked && self.pending_action.is_none();
        OfflineActivation {
            claim: self,
            prepare_open,
            prepared_task: None,
            may_advance: false,
        }
    }
}

impl<T: ReceiptTransport> OfflineActivation<'_, T> {
    /// First generation only. Create the canonical binding, not an action.
    /// Only allow advance after BOTH Go's prepare result and the same
    /// worker session's lease-bound selector agree on the task.
    pub fn prepare(&mut self) -> Result<(), ActivationError> {
        if !self.prepare_open {
            return Err(ActivationError::RecoveryOnly);
        }
        self.prepare_open = false;
        let body = serde_json::to_vec(&json!({
            "run_id": self.claim.grant.run_id, "generation": self.claim.grant.generation,
            "action_id": "", "observe": false, "prepare": true,
        }))
        .map_err(|_| ActivationError::PrepareUnknown)?;
        let reply = self
            .claim
            .transport
            .post(
                Destination::OfflineBroker,
                "/internal/v1/offline/step",
                &[("Content-Type", "application/json")],
                Some(&body),
                MAX_REPLY,
            )
            .map_err(|_| ActivationError::PrepareUnknown)?;
        if reply.status != 200 || reply.body.len() > MAX_REPLY {
            return Err(ActivationError::PrepareUnknown);
        }
        let response: PrepareReply =
            json_object(&reply.body).ok_or(ActivationError::PrepareUnknown)?;
        let PrepareState::Prepared = response.state;
        if !uuid(&response.task_id) || !response.action_id.is_empty() {
            return Err(ActivationError::PrepareUnknown);
        }
        self.prepared_task = Some(response.task_id);
        if self.assignment()?.is_none() {
            return Err(ActivationError::InvalidBinding);
        }
        self.may_advance = true;
        Ok(())
    }

    pub fn advance(&mut self) -> Result<Outcome, ActivationError> {
        if !self.may_advance {
            return Err(ActivationError::NotAuthorizedToAdvance);
        }
        self.may_advance = false;
        let reply = self
            .claim
            .advance_offline()
            .map_err(ActivationError::Advance)?;
        self.may_advance = reply.state == BrokerState::WaitingApproval;
        Ok(reply)
    }

    fn assignment(&mut self) -> Result<Option<String>, ActivationError> {
        let generation = self.claim.grant.generation.to_string();
        let path = format!(
            "/api/v1/runs/{}/offline-activation",
            self.claim.grant.run_id
        );
        let reply = self
            .claim
            .transport
            .get_worker_api(&path, &[("Lease-Generation", &generation)], MAX_REPLY)
            .map_err(|_| ActivationError::Unavailable)?;
        if reply.status != 200 {
            return Err(ActivationError::Unavailable);
        }
        if reply.body.len() > MAX_REPLY {
            return Err(ActivationError::InvalidBinding);
        }
        let assignment: Assignment =
            json_object(&reply.body).ok_or(ActivationError::InvalidBinding)?;
        if assignment.run_id != self.claim.grant.run_id {
            return Err(ActivationError::InvalidBinding);
        }
        match (assignment.state, assignment.task_id) {
            (AssignmentState::NotPrepared, None) if self.prepared_task.is_none() => Ok(None),
            (AssignmentState::Prepared, Some(id))
                if uuid(&id)
                    && self
                        .prepared_task
                        .as_ref()
                        .is_none_or(|expected| *expected == id) =>
            {
                Ok(Some(id))
            }
            _ => Err(ActivationError::InvalidBinding),
        }
    }

    /// No caller-provided task ID, no POST, no advancement, no retry.
    pub fn receipt_status(&mut self) -> Result<ReceiptStatus, ActivationError> {
        // Once recovery begins, do not use the handle to start or resume any
        // dispatch. Failed/ambiguous selector responses have the same fence.
        self.prepare_open = false;
        self.may_advance = false;
        let Some(task) = self.assignment()? else {
            return Ok(ReceiptStatus::NeedsReview);
        };
        self.claim
            .receipt_status(&task, None)
            .map_err(ActivationError::Proof)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Response, Transport, TransportError, claim};
    use serde_json::{Value, json};
    use std::collections::VecDeque;

    const RUN: &str = "92c82236-cdcb-4535-b10e-1ea6fa552203";
    const TASK: &str = "92c82236-cdcb-4535-b10e-1ea6fa552204";
    const ACTION: &str = "92c82236-cdcb-4535-b10e-1ea6fa552205";
    const RECEIPT: &str = "92c82236-cdcb-4535-b10e-1ea6fa552206";
    const STEP: &str = "/internal/v1/offline/step";
    const WHEN: &str = "2026-12-17T00:00:00Z";

    struct Wire(VecDeque<Call>);
    struct Call {
        destination: Destination,
        path: String,
        headers: Vec<(String, String)>,
        body: Option<Value>,
        response: Result<Response, TransportError>,
    }
    impl Transport for Wire {
        fn post(
            &mut self,
            destination: Destination,
            path: &str,
            headers: &[(&str, &str)],
            body: Option<&[u8]>,
            max: usize,
        ) -> Result<Response, TransportError> {
            let call = self.0.pop_front().expect("unexpected POST");
            assert_eq!((destination, path), (call.destination, call.path.as_str()));
            assert_eq!(
                call.headers,
                headers
                    .iter()
                    .map(|(k, v)| (k.to_string(), v.to_string()))
                    .collect::<Vec<_>>()
            );
            assert_eq!(call.body, body.map(|b| serde_json::from_slice(b).unwrap()));
            if path == STEP {
                assert_eq!(max, MAX_REPLY);
            }
            call.response
        }
    }
    impl ReceiptTransport for Wire {
        fn get_worker_api(
            &mut self,
            path: &str,
            headers: &[(&str, &str)],
            max: usize,
        ) -> Result<Response, TransportError> {
            let call = self.0.pop_front().expect("unexpected GET");
            assert_eq!(call.destination, Destination::Api);
            assert_eq!(path, call.path);
            assert_eq!(
                call.headers,
                headers
                    .iter()
                    .map(|(k, v)| (k.to_string(), v.to_string()))
                    .collect::<Vec<_>>()
            );
            assert!(call.body.is_none());
            assert_eq!(max, MAX_REPLY);
            call.response
        }
    }
    fn reply(status: u16, body: Value) -> Result<Response, TransportError> {
        Ok(Response {
            status,
            body: body.to_string().into_bytes(),
        })
    }
    fn grant(generation: i64) -> Call {
        Call {
            destination: Destination::Api,
            path: "/api/v1/claims".into(),
            headers: vec![],
            body: None,
            response: reply(
                200,
                json!({"run_id":RUN,"generation":generation,"case":{},"expires_at":WHEN}),
            ),
        }
    }
    fn broker(prepare: bool, response: Result<Response, TransportError>) -> Call {
        let mut body = json!({"run_id":RUN,"generation":1,"action_id":"","observe":false});
        if prepare {
            body["prepare"] = json!(true);
        }
        Call {
            destination: Destination::OfflineBroker,
            path: STEP.into(),
            headers: vec![("Content-Type".into(), "application/json".into())],
            body: Some(body),
            response,
        }
    }
    fn api(generation: i64, subpath: &str, response: Result<Response, TransportError>) -> Call {
        Call {
            destination: Destination::Api,
            path: format!("/api/v1/runs/{RUN}/{subpath}"),
            headers: vec![("Lease-Generation".into(), generation.to_string())],
            body: None,
            response,
        }
    }
    fn prepared(generation: i64) -> Call {
        api(
            generation,
            "offline-activation",
            reply(200, json!({"run_id":RUN,"state":"PREPARED","task_id":TASK})),
        )
    }
    fn prepare_reply() -> Call {
        broker(
            true,
            reply(
                200,
                json!({"state":"PREPARED","task_id":TASK,"action_id":""}),
            ),
        )
    }
    fn receipt(generation: i64) -> Call {
        api(
            generation,
            &format!("tasks/{TASK}/receipt-status"),
            reply(
                200,
                json!({"run_id":RUN,"task_id":TASK,"state":"COMPLETED","action_id":ACTION,"receipt_id":RECEIPT}),
            ),
        )
    }

    #[test]
    fn first_generation_requires_matching_bound_task_before_advancing() {
        let mut wire = Wire(
            [
                grant(1),
                prepare_reply(),
                prepared(1),
                api(
                    1,
                    "heartbeat",
                    reply(200, json!({"status":"RUNNING","expires_at":WHEN})),
                ),
                broker(
                    false,
                    reply(200, json!({"state":"WAITING_APPROVAL","action_id":ACTION})),
                ),
            ]
            .into(),
        );
        let mut worker = claim(&mut wire).unwrap().unwrap().into_offline_activation();
        assert_eq!(
            worker.advance(),
            Err(ActivationError::NotAuthorizedToAdvance)
        );
        worker.prepare().unwrap();
        assert_eq!(
            worker.advance().unwrap().state,
            BrokerState::WaitingApproval
        );
        assert!(wire.0.is_empty());
    }

    #[test]
    fn lost_prepare_then_read_only_recovery_and_no_reprepare() {
        let mut wire = Wire(
            [
                grant(1),
                broker(true, Err(TransportError)),
                prepared(1),
                api(
                    1,
                    &format!("tasks/{TASK}/receipt-status"),
                    reply(
                        200,
                        json!({"run_id":RUN,"task_id":TASK,"state":"NEEDS_REVIEW"}),
                    ),
                ),
            ]
            .into(),
        );
        let mut worker = claim(&mut wire).unwrap().unwrap().into_offline_activation();
        assert_eq!(worker.prepare(), Err(ActivationError::PrepareUnknown));
        assert_eq!(worker.prepare(), Err(ActivationError::RecoveryOnly));
        assert_eq!(worker.receipt_status(), Ok(ReceiptStatus::NeedsReview));
        assert_eq!(
            worker.advance(),
            Err(ActivationError::NotAuthorizedToAdvance)
        );
        assert!(wire.0.is_empty());
    }

    #[test]
    fn successor_uses_only_exact_lease_get_and_unbound_stays_uncertain() {
        let mut wire = Wire([grant(2), prepared(2), receipt(2)].into());
        let mut worker = claim(&mut wire).unwrap().unwrap().into_offline_activation();
        assert_eq!(worker.prepare(), Err(ActivationError::RecoveryOnly));
        assert!(matches!(
            worker.receipt_status(),
            Ok(ReceiptStatus::Completed { .. })
        ));
        assert_eq!(
            worker.advance(),
            Err(ActivationError::NotAuthorizedToAdvance)
        );
        assert!(wire.0.is_empty());

        let mut wire = Wire(
            [
                grant(2),
                api(
                    2,
                    "offline-activation",
                    reply(200, json!({"state":"NOT_PREPARED","run_id":RUN})),
                ),
            ]
            .into(),
        );
        let mut worker = claim(&mut wire).unwrap().unwrap().into_offline_activation();
        assert_eq!(worker.receipt_status(), Ok(ReceiptStatus::NeedsReview));
        assert_eq!(
            worker.advance(),
            Err(ActivationError::NotAuthorizedToAdvance)
        );
        assert!(wire.0.is_empty());
    }

    #[test]
    fn wrong_scope_untrusted_binding_and_terminal_no_claim_fail_closed() {
        for (status, body) in [
            (403, json!({})),
            (
                200,
                json!({"state":"PREPARED","task_id":TASK,"run_id":ACTION}),
            ),
            (
                200,
                json!({"state":"NOT_PREPARED","run_id":RUN,"task_id":TASK}),
            ),
            (200, json!({"state":"PREPARED","run_id":RUN})),
            (200, json!(["PREPARED", RUN, TASK])),
        ] {
            let mut wire =
                Wire([grant(2), api(2, "offline-activation", reply(status, body))].into());
            let mut worker = claim(&mut wire).unwrap().unwrap().into_offline_activation();
            assert!(worker.receipt_status().is_err());
            assert_eq!(
                worker.advance(),
                Err(ActivationError::NotAuthorizedToAdvance)
            );
            assert!(wire.0.is_empty());
        }

        let mut wire = Wire(
            [
                grant(1),
                prepare_reply(),
                api(
                    1,
                    "offline-activation",
                    reply(
                        200,
                        json!({"run_id":RUN,"state":"PREPARED","task_id":ACTION}),
                    ),
                ),
            ]
            .into(),
        );
        let mut worker = claim(&mut wire).unwrap().unwrap().into_offline_activation();
        assert_eq!(worker.prepare(), Err(ActivationError::InvalidBinding));
        assert_eq!(
            worker.advance(),
            Err(ActivationError::NotAuthorizedToAdvance)
        );
        assert!(wire.0.is_empty());

        let mut denied = grant(2);
        denied.response = reply(409, json!({}));
        let mut wire = Wire([denied].into());
        assert!(claim(&mut wire).unwrap().is_none());
        assert!(wire.0.is_empty());
    }
}
