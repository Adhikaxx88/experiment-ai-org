//! Client-side protocol adapter for the existing Nusa authoritative run lease.
#![forbid(unsafe_code)]

use serde::Deserialize;
use serde_json::{Map, Value, json};

const CONTROL_MAX: usize = 262_144;
const BROKER_MAX: usize = 4_096;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Destination {
    Api,
    OfflineBroker,
}

/// The integrator supplies an authenticated POST transport. It must read at
/// most max_body+1 bytes, apply deadlines, forbid redirects and automatic
/// retries, and bind each destination to its configured private origin.
pub trait Transport {
    fn post(
        &mut self,
        destination: Destination,
        path: &str,
        headers: &[(&str, &str)],
        body: Option<&[u8]>,
        max_body: usize,
    ) -> Result<Response, TransportError>;
}

#[derive(Debug, PartialEq, Eq)]
pub struct TransportError;

pub struct Response {
    pub status: u16,
    pub body: Vec<u8>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    ClaimUnavailable,
    InvalidReply,
    InvalidAction,
    LeaseLost,
    NotRunnable,
    DispatchUnknown,
}

#[derive(Deserialize)]
struct Grant {
    run_id: String,
    generation: i64,
    case: Map<String, Value>,
    expires_at: String,
}

#[derive(Deserialize)]
struct Heartbeat {
    status: String,
    expires_at: String,
}

/// Non-cloneable grant bound to the same transport/session that claimed it.
/// Not an authorization token: the Broker verifies DB state again under lock.
pub struct Claim<'a, T> {
    transport: &'a mut T,
    grant: Grant,
    blocked: bool,
}

fn uuid(value: &str) -> bool {
    value.len() == 36
        && value.bytes().enumerate().all(|(i, b)| match i {
            8 | 13 | 18 | 23 => b == b'-',
            _ => b.is_ascii_digit() || (b'a'..=b'f').contains(&b),
        })
}

/// Claims from the API. HTTP 409 means no grant; deadlines and other failures
/// mean unavailable, not a local fallback and not an automatic retry.
pub fn claim<T: Transport>(transport: &mut T) -> Result<Option<Claim<'_, T>>, Error> {
    let response = transport
        .post(Destination::Api, "/api/v1/claims", &[], None, CONTROL_MAX)
        .map_err(|_| Error::ClaimUnavailable)?;
    if response.body.len() > CONTROL_MAX {
        return Err(Error::InvalidReply);
    }
    if response.status == 409 {
        return Ok(None);
    }
    if response.status != 200 {
        return Err(Error::ClaimUnavailable);
    }
    let grant: Grant = serde_json::from_slice(&response.body).map_err(|_| Error::InvalidReply)?;
    if !uuid(&grant.run_id) || grant.generation < 1 || grant.expires_at.is_empty() {
        return Err(Error::InvalidReply);
    }
    Ok(Some(Claim {
        transport,
        grant,
        blocked: false,
    }))
}

impl<T: Transport> Claim<'_, T> {
    pub fn run_id(&self) -> &str {
        &self.grant.run_id
    }

    pub fn generation(&self) -> i64 {
        self.grant.generation
    }

    pub fn case(&self) -> &Map<String, Value> {
        &self.grant.case
    }

    /// Executes only the existing offline simulation endpoint. Every
    /// attempt renews through the API; the Broker still fences a takeover
    /// in the race between the renewal and dispatch.
    pub fn advance_offline(
        &mut self,
        action_id: Option<&str>,
    ) -> Result<Map<String, Value>, Error> {
        if self.blocked {
            return Err(Error::LeaseLost);
        }
        if action_id.is_some_and(|id| !uuid(id)) {
            return Err(Error::InvalidAction);
        }
        // Leave blocked on uncertain outcomes, protocol errors, or lease loss.
        self.blocked = true;
        let generation = self.grant.generation.to_string();
        let path = format!("/api/v1/runs/{}/heartbeat", self.grant.run_id);
        let renewal = self
            .transport
            .post(
                Destination::Api,
                &path,
                &[("Lease-Generation", &generation)],
                None,
                CONTROL_MAX,
            )
            .map_err(|_| Error::LeaseLost)?;
        if renewal.status != 200 || renewal.body.len() > CONTROL_MAX {
            return Err(Error::LeaseLost);
        }
        let heartbeat: Heartbeat =
            serde_json::from_slice(&renewal.body).map_err(|_| Error::InvalidReply)?;
        if heartbeat.expires_at.is_empty() {
            return Err(Error::InvalidReply);
        }
        if !matches!(
            heartbeat.status.as_str(),
            "RUNNING" | "WAITING_APPROVAL" | "STOPPING"
        ) {
            return Err(Error::NotRunnable);
        }

        let data = serde_json::to_vec(&json!({
            "run_id": self.grant.run_id,
            "generation": self.grant.generation,
            "action_id": action_id.unwrap_or(""),
            "observe": false,
        }))
        .map_err(|_| Error::InvalidReply)?;
        let result = self
            .transport
            .post(
                Destination::OfflineBroker,
                "/internal/v1/offline/step",
                &[("Content-Type", "application/json")],
                Some(&data),
                BROKER_MAX,
            )
            .map_err(|_| Error::DispatchUnknown)?;
        if result.status != 200 || result.body.len() > BROKER_MAX {
            return Err(Error::DispatchUnknown);
        }
        let body: Map<String, Value> =
            serde_json::from_slice(&result.body).map_err(|_| Error::DispatchUnknown)?;
        let state = body.get("state").and_then(Value::as_str);
        if state.is_none_or(str::is_empty) {
            return Err(Error::DispatchUnknown);
        }
        self.blocked = !matches!(state, Some("WAITING_APPROVAL"));
        Ok(body)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::VecDeque;

    const RUN: &str = "92c82236-cdcb-4535-b10e-1ea6fa552203";
    const WHEN: &str = "2099-01-01T01:00:00Z";
    const CLAIM_PATH: &str = "/api/v1/claims";
    const STEP_PATH: &str = "/internal/v1/offline/step";
    type Script = (Destination, String, Result<Response, TransportError>);

    struct Fake(VecDeque<Script>);
    impl Transport for Fake {
        fn post(
            &mut self,
            dest: Destination,
            path: &str,
            headers: &[(&str, &str)],
            body: Option<&[u8]>,
            max: usize,
        ) -> Result<Response, TransportError> {
            let (expected, expected_path, result) =
                self.0.pop_front().expect("unexpected HTTP call");
            assert_eq!((dest, path), (expected, expected_path.as_str()));
            match dest {
                Destination::Api => {
                    assert!(body.is_none());
                    assert_eq!(max, CONTROL_MAX);
                    if path == CLAIM_PATH {
                        assert!(headers.is_empty());
                    } else {
                        assert_eq!(headers, &[("Lease-Generation", "7")]);
                    }
                }
                Destination::OfflineBroker => {
                    assert_eq!(max, BROKER_MAX);
                    assert_eq!(headers, &[("Content-Type", "application/json")]);
                    assert_eq!(
                        serde_json::from_slice::<Value>(body.unwrap()).unwrap(),
                        json!({
                            "run_id": RUN, "generation": 7, "action_id": "", "observe": false
                        })
                    );
                }
            }
            result
        }
    }

    fn rpc(dest: Destination, path: &str, status: u16, body: Value) -> Script {
        (
            dest,
            path.into(),
            Ok(Response {
                status,
                body: body.to_string().into_bytes(),
            }),
        )
    }

    fn grant() -> Value {
        json!({"run_id":RUN,"generation":7,"case":{"goal":"fixture"},"expires_at":WHEN})
    }

    fn claim_reply() -> Script {
        rpc(Destination::Api, CLAIM_PATH, 200, grant())
    }

    fn heartbeat(status: u16, body: Value) -> Script {
        rpc(
            Destination::Api,
            &format!("/api/v1/runs/{RUN}/heartbeat"),
            status,
            body,
        )
    }

    #[test]
    fn handles_only_the_authoritative_grant_one_client_receives() {
        let [mut winner, mut other] = [
            Fake(
                [
                    claim_reply(),
                    heartbeat(200, json!({"status":"RUNNING","expires_at":WHEN})),
                    rpc(
                        Destination::OfflineBroker,
                        STEP_PATH,
                        200,
                        json!({"state":"WAITING_APPROVAL"}),
                    ),
                ]
                .into(),
            ),
            Fake([rpc(Destination::Api, CLAIM_PATH, 409, json!({}))].into()),
        ];
        let mut lease = claim(&mut winner).unwrap().unwrap();
        assert!(claim(&mut other).unwrap().is_none());
        assert_eq!(lease.generation(), 7);
        assert_eq!(lease.run_id(), RUN);
        assert_eq!(lease.case()["goal"], "fixture");
        assert_eq!(
            lease.advance_offline(None).unwrap()["state"],
            "WAITING_APPROVAL"
        );
        assert!(winner.0.is_empty() && other.0.is_empty());
    }

    #[test]
    fn stale_or_expired_lease_cannot_send_a_broker_request() {
        let mut worker = Fake([claim_reply(), heartbeat(409, json!({}))].into());
        let mut lease = claim(&mut worker).unwrap().unwrap();
        assert_eq!(lease.advance_offline(None), Err(Error::LeaseLost));
        assert_eq!(lease.advance_offline(None), Err(Error::LeaseLost));
        assert!(worker.0.is_empty());
    }

    #[test]
    fn takeover_between_heartbeat_and_dispatch_never_replays_locally() {
        let mut worker = Fake(
            [
                claim_reply(),
                heartbeat(200, json!({"status":"RUNNING","expires_at":WHEN})),
                rpc(Destination::OfflineBroker, STEP_PATH, 403, json!({})),
            ]
            .into(),
        );
        let mut lease = claim(&mut worker).unwrap().unwrap();
        assert_eq!(lease.advance_offline(None), Err(Error::DispatchUnknown));
        assert_eq!(lease.advance_offline(None), Err(Error::LeaseLost));
        assert!(worker.0.is_empty());
    }

    #[test]
    fn rejects_malformed_scope_and_generation_without_creating_a_lease() {
        for (field, value) in [
            ("generation", json!(0)),
            ("generation", json!(7.5)),
            ("run_id", json!("../../claims")),
            ("case", json!(null)),
            ("expires_at", json!("")),
        ] {
            let mut body = grant();
            body[field] = value;
            let mut worker = Fake([rpc(Destination::Api, CLAIM_PATH, 200, body)].into());
            assert!(matches!(claim(&mut worker), Err(Error::InvalidReply)));
        }
    }

    #[test]
    fn never_dispatches_for_terminal_or_unrecognized_status() {
        for status in ["COMPLETED", "NEEDS_REVIEW", "new-status"] {
            let mut worker = Fake(
                [
                    claim_reply(),
                    heartbeat(200, json!({"status":status,"expires_at":WHEN})),
                ]
                .into(),
            );
            let mut lease = claim(&mut worker).unwrap().unwrap();
            assert_eq!(lease.advance_offline(None), Err(Error::NotRunnable));
            assert!(worker.0.is_empty());
        }
    }
}
