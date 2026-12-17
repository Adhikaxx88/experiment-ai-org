//! Read proof from the exact Go receipt-status endpoint, without advancing a run.
use crate::{Claim, Response, Transport, TransportError, json_object, uuid};
use serde::{Deserialize, Deserializer};

const MAX_REPLY: usize = 4_096;

/// Uses the same authenticated API session, worker identity and project
/// as Transport::post to the API. It must perform one private GET with no
/// body, no redirects, retries, or cached response; bound read and deadline.
pub trait ReceiptTransport: Transport {
    fn get_worker_api(
        &mut self,
        path: &str,
        headers: &[(&str, &str)],
        max_body: usize,
    ) -> Result<Response, TransportError>;
}

#[derive(Debug, PartialEq, Eq)]
pub enum ReceiptError {
    InvalidCheckpoint,
    Unavailable,
    InvalidReply,
}

/// This is a view of the existing Go proof, never permission to redispatch.
#[derive(Debug, PartialEq, Eq)]
pub enum ReceiptStatus {
    NeedsReview,
    Completed {
        action_id: String,
        receipt_id: String,
    },
}

#[derive(Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
enum State {
    NeedsReview,
    Completed,
}

fn optional_id<'de, D: Deserializer<'de>>(d: D) -> Result<Option<String>, D::Error> {
    String::deserialize(d).map(Some)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Envelope {
    run_id: String,
    task_id: String,
    state: State,
    #[serde(default, deserialize_with = "optional_id")]
    action_id: Option<String>,
    #[serde(default, deserialize_with = "optional_id")]
    receipt_id: Option<String>,
}

impl<T: ReceiptTransport> Claim<'_, T> {
    /// Query the current lease's exact task using IDs from trusted local
    /// checkpoint state (never from the opaque Case or model output).
    /// Does not renew the lease, alter claim state, or send any POST.
    pub fn receipt_status(
        &mut self,
        task_id: &str,
        checkpoint_action_id: Option<&str>,
    ) -> Result<ReceiptStatus, ReceiptError> {
        let pinned = self.pending_action.as_deref();
        if !uuid(task_id)
            || checkpoint_action_id.is_some_and(|v| !uuid(v))
            || pinned
                .zip(checkpoint_action_id)
                .is_some_and(|(a, b)| a != b)
        {
            return Err(ReceiptError::InvalidCheckpoint);
        }
        let expected = pinned.or(checkpoint_action_id);
        let generation = self.grant.generation.to_string();
        let path = format!(
            "/api/v1/runs/{}/tasks/{task_id}/receipt-status",
            self.grant.run_id
        );
        let result = self
            .transport
            .get_worker_api(&path, &[("Lease-Generation", &generation)], MAX_REPLY)
            .map_err(|_| ReceiptError::Unavailable)?;
        if result.status != 200 {
            return Err(ReceiptError::Unavailable);
        }
        if result.body.len() > MAX_REPLY {
            return Err(ReceiptError::InvalidReply);
        }
        let envelope: Envelope = json_object(&result.body).ok_or(ReceiptError::InvalidReply)?;
        if envelope.run_id != self.grant.run_id
            || envelope.task_id != task_id
            || envelope
                .action_id
                .as_deref()
                .is_some_and(|v| !uuid(v) || expected.is_some_and(|id| id != v))
            || envelope.receipt_id.as_deref().is_some_and(|v| !uuid(v))
        {
            return Err(ReceiptError::InvalidReply);
        }
        match (envelope.state, envelope.action_id, envelope.receipt_id) {
            (State::NeedsReview, _, None) => Ok(ReceiptStatus::NeedsReview),
            (State::Completed, Some(action_id), Some(receipt_id)) => Ok(ReceiptStatus::Completed {
                action_id,
                receipt_id,
            }),
            _ => Err(ReceiptError::InvalidReply),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Destination, Error, claim};
    use serde_json::{Value, json};

    const RUN: &str = "92c82236-cdcb-4535-b10e-1ea6fa552203";
    const TASK: &str = "92c82236-cdcb-4535-b10e-1ea6fa552204";
    const ACTION: &str = "92c82236-cdcb-4535-b10e-1ea6fa552205";
    const RECEIPT: &str = "92c82236-cdcb-4535-b10e-1ea6fa552206";
    const EXPIRY: &str = "2025-12-01T10:04:22.24Z";

    struct Wire {
        reply: Option<Result<Response, TransportError>>,
        posts: usize,
        generation: i64,
    }

    fn response(status: u16, body: Value) -> Response {
        Response {
            status,
            body: body.to_string().into_bytes(),
        }
    }

    impl Transport for Wire {
        fn post(
            &mut self,
            destination: Destination,
            path: &str,
            _: &[(&str, &str)],
            _: Option<&[u8]>,
            _: usize,
        ) -> Result<Response, TransportError> {
            self.posts += 1;
            assert!(
                self.generation == 1 || self.posts == 1,
                "takeover must not send any POST after claim"
            );
            match self.posts {
                1 => {
                    assert_eq!((destination, path), (Destination::Api, "/api/v1/claims"));
                    Ok(response(
                        200,
                        json!({"run_id":RUN,"generation":self.generation,"case":{},"expires_at":EXPIRY}),
                    ))
                }
                2 => {
                    assert_eq!(
                        (destination, path),
                        (
                            Destination::Api,
                            format!("/api/v1/runs/{RUN}/heartbeat").as_str()
                        )
                    );
                    Ok(response(
                        200,
                        json!({"expires_at":EXPIRY,"status":"RUNNING"}),
                    ))
                }
                3 => {
                    assert_eq!(
                        (destination, path),
                        (Destination::OfflineBroker, "/internal/v1/offline/step")
                    );
                    Err(TransportError)
                }
                _ => panic!("unexpected retry or POST after receipt lookup"),
            }
        }
    }

    impl ReceiptTransport for Wire {
        fn get_worker_api(
            &mut self,
            path: &str,
            headers: &[(&str, &str)],
            max: usize,
        ) -> Result<Response, TransportError> {
            assert_eq!(
                path,
                format!("/api/v1/runs/{RUN}/tasks/{TASK}/receipt-status")
            );
            assert_eq!(
                headers,
                &[("Lease-Generation", self.generation.to_string().as_str())]
            );
            assert_eq!(max, MAX_REPLY);
            self.reply.take().expect("unexpected GET or retry")
        }
    }

    fn complete() -> Value {
        json!({"run_id":RUN,"task_id":TASK,"state":"COMPLETED","action_id":ACTION,"receipt_id":RECEIPT})
    }

    fn check_reply(reply: Result<Response, TransportError>) -> Result<ReceiptStatus, ReceiptError> {
        let mut wire = Wire {
            reply: Some(reply),
            posts: 0,
            generation: 1,
        };
        let mut lease = claim(&mut wire).unwrap().unwrap();
        assert_eq!(lease.advance_offline(), Err(Error::DispatchUnknown));
        let decision = lease.receipt_status(TASK, Some(ACTION));
        assert_eq!(lease.advance_offline(), Err(Error::LeaseLost));
        assert_eq!(wire.posts, 3);
        assert!(wire.reply.is_none());
        decision
    }

    #[test]
    fn unknown_dispatch_reads_verified_receipt_without_reopening_lease() {
        assert_eq!(
            check_reply(Ok(response(200, complete()))),
            Ok(ReceiptStatus::Completed {
                action_id: ACTION.into(),
                receipt_id: RECEIPT.into(),
            })
        );
        for body in [
            json!({"run_id":RUN,"task_id":TASK,"state":"NEEDS_REVIEW"}),
            json!({"run_id":RUN,"task_id":TASK,"state":"NEEDS_REVIEW","action_id":ACTION}),
        ] {
            assert_eq!(
                check_reply(Ok(response(200, body))),
                Ok(ReceiptStatus::NeedsReview)
            );
        }
    }

    #[test]
    fn stale_lease_wrong_actor_or_scope_and_transport_errors_do_not_return_receipts() {
        for status in [401, 403, 404, 409, 500] {
            assert_eq!(
                check_reply(Ok(response(status, complete()))),
                Err(ReceiptError::Unavailable)
            );
        }
        assert_eq!(
            check_reply(Err(TransportError)),
            Err(ReceiptError::Unavailable)
        );
    }

    #[test]
    fn rejects_echo_swaps_and_invalid_or_contradictory_envelopes() {
        for (field, value) in [
            ("run_id", json!(TASK)),
            ("task_id", json!(RUN)),
            ("action_id", json!(TASK)),
            ("receipt_id", json!("not-a-uuid")),
            ("state", json!("NEEDS_REVIEW")),
            ("state", json!("completed")),
            ("receipt_id", json!(null)),
            ("output", json!("unexpected field")),
        ] {
            let mut body = complete();
            body[field] = value;
            assert_eq!(
                check_reply(Ok(response(200, body))),
                Err(ReceiptError::InvalidReply)
            );
        }
        for body in [
            json!([RUN, TASK, "COMPLETED", ACTION, RECEIPT]),
            json!({"run_id":RUN,"task_id":TASK,"state":"COMPLETED","action_id":ACTION}),
        ] {
            assert_eq!(
                check_reply(Ok(response(200, body))),
                Err(ReceiptError::InvalidReply)
            );
        }
        assert_eq!(
            check_reply(Ok(Response {
                status: 200,
                body: vec![b' '; MAX_REPLY + 1]
            })),
            Err(ReceiptError::InvalidReply)
        );
    }

    #[test]
    fn invalid_checkpoint_or_conflicting_pinned_action_cannot_start_get() {
        let mut wire = Wire {
            reply: None,
            posts: 0,
            generation: 1,
        };
        let mut lease = claim(&mut wire).unwrap().unwrap();
        lease.pending_action = Some(ACTION.into());
        for (task, expected) in [
            ("../receipt-status", None),
            (TASK, Some("bad")),
            (TASK, Some(RUN)),
        ] {
            assert_eq!(
                lease.receipt_status(task, expected),
                Err(ReceiptError::InvalidCheckpoint)
            );
        }
        assert_eq!(wire.posts, 1);
    }

    #[test]
    fn first_reply_lost_then_successor_recovers_proof_without_dispatch() {
        let mut first = Wire {
            reply: None,
            posts: 0,
            generation: 1,
        };
        let mut initial = claim(&mut first).unwrap().unwrap();
        assert_eq!(initial.advance_offline(), Err(Error::DispatchUnknown));
        assert_eq!(first.posts, 3);

        for (reply, expected) in [
            (
                response(200, complete()),
                Ok(ReceiptStatus::Completed {
                    action_id: ACTION.into(),
                    receipt_id: RECEIPT.into(),
                }),
            ),
            (
                response(
                    200,
                    json!({"run_id": RUN, "task_id": TASK, "state": "NEEDS_REVIEW"}),
                ),
                Ok(ReceiptStatus::NeedsReview),
            ),
            (response(403, json!({})), Err(ReceiptError::Unavailable)),
        ] {
            // New process and transport, no in-memory state from generation 1.
            let mut successor = Wire {
                reply: Some(Ok(reply)),
                posts: 0,
                generation: 2,
            };
            let mut replacement = claim(&mut successor).unwrap().unwrap();
            assert!(replacement.is_recovery_only());
            assert_eq!(replacement.advance_offline(), Err(Error::RecoveryRequired));
            assert_eq!(replacement.receipt_status(TASK, None), expected);
            assert_eq!(replacement.advance_offline(), Err(Error::RecoveryRequired));
            assert_eq!(successor.posts, 1);
            assert!(successor.reply.is_none());
        }
    }
}
