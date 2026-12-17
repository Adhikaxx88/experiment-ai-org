//! Client-side protocol adapter for the existing Nusa authoritative run lease.
#![forbid(unsafe_code)]

#[cfg(feature = "loopback-http")]
pub mod loopback_http;
pub mod offline_activation;
pub mod receipt_status;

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
    LeaseLost,
    RecoveryRequired,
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
    pending_action: Option<String>,
}

fn uuid(value: &str) -> bool {
    value.len() == 36
        && value.bytes().enumerate().all(|(i, b)| match i {
            8 | 13 | 18 | 23 => b == b'-',
            _ => b.is_ascii_digit() || (b'a'..=b'f').contains(&b),
        })
}

/// Go time.Time marshals RFC3339Nano: strict calendar fields, optional
/// 1–9 fractional digits without trailing zeroes, and Z or a numeric offset.
/// This validates shape only; PostgreSQL owns expiry and generation.
fn wire_time(value: &str) -> bool {
    fn dec(s: &[u8]) -> Option<u32> {
        s.iter().try_fold(0, |n, &b| {
            b.is_ascii_digit().then(|| n * 10 + u32::from(b - b'0'))
        })
    }

    let b = value.as_bytes();
    if b.len() < 20 || b.len() > 35 || [b[4], b[7], b[10], b[13], b[16]] != *b"--T::" {
        return false;
    }
    let (Some(y), Some(m), Some(d), Some(h), Some(min), Some(sec)) = (
        dec(&b[..4]),
        dec(&b[5..7]),
        dec(&b[8..10]),
        dec(&b[11..13]),
        dec(&b[14..16]),
        dec(&b[17..19]),
    ) else {
        return false;
    };
    let leap = y.is_multiple_of(4) && (!y.is_multiple_of(100) || y.is_multiple_of(400));
    let max_days = match m {
        2 => 28 + u32::from(leap),
        4 | 6 | 9 | 11 => 30,
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        _ => return false,
    };
    if d == 0 || d > max_days || h > 23 || min > 59 || sec > 59 {
        return false;
    }
    let mut suffix = &b[19..];
    if let Some(rest) = suffix.strip_prefix(b".") {
        let count = rest.iter().take_while(|c| c.is_ascii_digit()).count();
        if !(1..=9).contains(&count) || rest[count - 1] == b'0' {
            return false;
        }
        suffix = &rest[count..];
    }
    match suffix {
        b"Z" => true,
        [b'+' | b'-', a, b, b':', c, d] => {
            matches!((dec(&[*a, *b]), dec(&[*c, *d])), (Some(h), Some(m)) if h <= 23 && m <= 59 && (h != 0 || m != 0))
        }
        _ => false,
    }
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum BrokerState {
    Queued,
    Running,
    WaitingApproval,
    Stopping,
    Completed,
    Failed,
    Cancelled,
    NeedsReview,
    Deny,
    QuotaExhausted,
}

#[derive(Debug, Deserialize, PartialEq, Eq)]
pub struct Outcome {
    pub state: BrokerState,
    pub action_id: String,
    pub receipt_id: Option<String>,
    pub output: Option<String>,
}

// Serde's derived struct deserializer also accepts positional sequences.
// Go sends object envelopes; checking the first JSON token preserves serde's
// duplicate-field checks without a second parse or a generic Value roundtrip.
fn json_object<'de, T: Deserialize<'de>>(bytes: &'de [u8]) -> Option<T> {
    if bytes
        .iter()
        .find(|&&b| !matches!(b, b' ' | b'\t' | b'\r' | b'\n'))
        != Some(&b'{')
    {
        return None;
    }
    serde_json::from_slice(bytes).ok()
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
    let grant: Grant = json_object(&response.body).ok_or(Error::InvalidReply)?;
    if !uuid(&grant.run_id) || grant.generation < 1 || !wire_time(&grant.expires_at) {
        return Err(Error::InvalidReply);
    }
    Ok(Some(Claim {
        transport,
        grant,
        blocked: false,
        pending_action: None,
    }))
}

impl<T: Transport> Claim<'_, T> {
    pub fn run_id(&self) -> &str {
        &self.grant.run_id
    }

    pub fn generation(&self) -> i64 {
        self.grant.generation
    }

    /// A replacement lease may read receipt status but may not dispatch.
    /// PostgreSQL's claim generation only increases for the same run.
    pub fn is_recovery_only(&self) -> bool {
        self.grant.generation != 1
    }

    /// Opaque Go API Case object. This adapter checks only its JSON object shape.
    pub fn case(&self) -> &Map<String, Value> {
        &self.grant.case
    }

    /// Executes only the existing offline simulation endpoint. Every
    /// attempt renews through the API; the Broker still fences a takeover
    /// in the race between the renewal and dispatch.
    pub fn advance_offline(&mut self) -> Result<Outcome, Error> {
        // A takeover cannot infer from missing local state that there was no
        // previous external dispatch. Block before heartbeat or mutation.
        if self.is_recovery_only() {
            return Err(Error::RecoveryRequired);
        }
        if self.blocked {
            return Err(Error::LeaseLost);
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
        let heartbeat: Heartbeat = json_object(&renewal.body).ok_or(Error::InvalidReply)?;
        if !wire_time(&heartbeat.expires_at) {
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
            "action_id": self.pending_action.as_deref().unwrap_or(""),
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
        let body: Outcome = json_object(&result.body).ok_or(Error::DispatchUnknown)?;
        if (!body.action_id.is_empty() && !uuid(&body.action_id))
            || (matches!(
                body.state,
                BrokerState::WaitingApproval | BrokerState::Completed
            ) && body.action_id.is_empty())
            || (!body.action_id.is_empty()
                && self
                    .pending_action
                    .as_ref()
                    .is_some_and(|id| *id != body.action_id))
            || body.receipt_id.as_ref().is_some_and(|id| !uuid(id))
        {
            return Err(Error::DispatchUnknown);
        }
        if body.state == BrokerState::WaitingApproval {
            self.pending_action = Some(body.action_id.clone());
            self.blocked = false;
        }
        Ok(body)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::VecDeque;

    const RUN: &str = "92c82236-cdcb-4535-b10e-1ea6fa552203";
    const ACTION: &str = "98c82236-cdcb-4535-b10e-1ea6fa552203";
    const WHEN: &str = "2099-01-01T01:00:00Z";
    const CLAIM_PATH: &str = "/api/v1/claims";
    const STEP_PATH: &str = "/internal/v1/offline/step";
    type Script = (
        Destination,
        String,
        &'static str,
        Result<Response, TransportError>,
    );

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
            let (expected, expected_path, expected_action, result) =
                self.0.pop_front().expect("unexpected HTTP call");
            assert_eq!((dest, path), (expected, expected_path.as_str()));
            match dest {
                Destination::Api => {
                    assert!(body.is_none());
                    assert_eq!(max, CONTROL_MAX);
                    if path == CLAIM_PATH {
                        assert!(headers.is_empty());
                    } else {
                        assert_eq!(headers, &[("Lease-Generation", "1")]);
                    }
                }
                Destination::OfflineBroker => {
                    assert_eq!(max, BROKER_MAX);
                    assert_eq!(headers, &[("Content-Type", "application/json")]);
                    assert_eq!(
                        serde_json::from_slice::<Value>(body.unwrap()).unwrap(),
                        json!({
                            "run_id": RUN, "generation": 1, "action_id": expected_action, "observe": false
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
            "",
            Ok(Response {
                status,
                body: body.to_string().into_bytes(),
            }),
        )
    }

    fn grant() -> Value {
        json!({"run_id":RUN,"generation":1,"case":{"goal":"fixture"},"expires_at":WHEN})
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
                        json!({"state":"WAITING_APPROVAL","action_id":ACTION}),
                    ),
                ]
                .into(),
            ),
            Fake([rpc(Destination::Api, CLAIM_PATH, 409, json!({}))].into()),
        ];
        let mut lease = claim(&mut winner).unwrap().unwrap();
        assert!(claim(&mut other).unwrap().is_none());
        assert_eq!(lease.generation(), 1);
        assert_eq!(lease.run_id(), RUN);
        assert_eq!(lease.case()["goal"], "fixture");
        assert_eq!(
            lease.advance_offline().unwrap().state,
            BrokerState::WaitingApproval
        );
        assert!(winner.0.is_empty() && other.0.is_empty());
    }

    #[test]
    fn stale_or_expired_lease_cannot_send_a_broker_request() {
        let mut worker = Fake([claim_reply(), heartbeat(409, json!({}))].into());
        let mut lease = claim(&mut worker).unwrap().unwrap();
        assert_eq!(lease.advance_offline(), Err(Error::LeaseLost));
        assert_eq!(lease.advance_offline(), Err(Error::LeaseLost));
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
        assert_eq!(lease.advance_offline(), Err(Error::DispatchUnknown));
        assert_eq!(lease.advance_offline(), Err(Error::LeaseLost));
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
            assert_eq!(lease.advance_offline(), Err(Error::NotRunnable));
            assert!(worker.0.is_empty());
        }
    }

    fn offline(state: &str, id: &str, expected_action: &'static str) -> Script {
        let mut request = rpc(
            Destination::OfflineBroker,
            STEP_PATH,
            200,
            json!({"state":state,"action_id":id}),
        );
        request.2 = expected_action;
        request
    }
    fn running(expires_at: &str) -> Script {
        heartbeat(200, json!({"status":"RUNNING","expires_at":expires_at}))
    }

    #[test]
    fn go_waiting_approval_then_resume_echoes_the_pinned_action() {
        let mut transport = Fake(
            [
                claim_reply(),
                running("2000-02-29T21:57:03.123456789+07:00"),
                offline("WAITING_APPROVAL", ACTION, ""),
                running(WHEN),
                offline("COMPLETED", ACTION, ACTION),
            ]
            .into(),
        );
        let mut lease = claim(&mut transport).unwrap().unwrap();
        assert_eq!(
            lease.advance_offline().unwrap().state,
            BrokerState::WaitingApproval
        );
        assert_eq!(
            lease.advance_offline().unwrap().state,
            BrokerState::Completed
        );
        assert_eq!(lease.advance_offline(), Err(Error::LeaseLost));
        assert!(transport.0.is_empty());
    }

    #[test]
    fn waiting_without_a_valid_id_unknown_state_and_returned_id_swap_block_dispatch() {
        for response in [
            json!({"state":"WAITING_APPROVAL"}),
            json!({"state":"WAITING_APPROVAL","action_id":""}),
            json!({"state":"WAITING_APPROVAL","action_id":"not-an-id"}),
            json!({"state":"UNKNOWN","action_id":ACTION}),
        ] {
            let mut transport = Fake(
                [
                    claim_reply(),
                    running(WHEN),
                    rpc(Destination::OfflineBroker, STEP_PATH, 200, response),
                ]
                .into(),
            );
            let mut lease = claim(&mut transport).unwrap().unwrap();
            assert_eq!(lease.advance_offline(), Err(Error::DispatchUnknown));
            assert_eq!(lease.advance_offline(), Err(Error::LeaseLost));
        }
        let mut transport = Fake(
            [
                claim_reply(),
                running(WHEN),
                offline("WAITING_APPROVAL", ACTION, ""),
                running(WHEN),
                offline("COMPLETED", RUN, ACTION),
            ]
            .into(),
        );
        let mut lease = claim(&mut transport).unwrap().unwrap();
        lease.advance_offline().unwrap();
        assert_eq!(lease.advance_offline(), Err(Error::DispatchUnknown));
    }

    #[test]
    fn rejects_bad_expiry_in_both_claim_and_heartbeat() {
        for bad in [
            "",
            "now",
            "2025-02-29T02:00:00Z",
            "2024-02-29T24:00:00Z",
            "2024-02-29 02:00:00Z",
            "2024-02-29T02:00:00.010Z",
            "2024-02-29T02:00:00.1234567891Z",
            "2024-02-29T02:00:00+09:99",
            "2024-02-29T02:00:00+00:00",
        ] {
            let mut malformed = grant();
            malformed["expires_at"] = json!(bad);
            let mut invalid_claim =
                Fake([rpc(Destination::Api, CLAIM_PATH, 200, malformed)].into());
            assert!(
                matches!(claim(&mut invalid_claim), Err(Error::InvalidReply)),
                "{bad}"
            );
            let mut transport = Fake([claim_reply(), running(bad)].into());
            let mut lease = claim(&mut transport).unwrap().unwrap();
            assert_eq!(lease.advance_offline(), Err(Error::InvalidReply), "{bad}");
            assert_eq!(lease.advance_offline(), Err(Error::LeaseLost));
        }
    }

    #[test]
    fn positional_grant_is_not_a_lease() {
        let mut transport = Fake(
            [rpc(
                Destination::Api,
                CLAIM_PATH,
                200,
                json!([RUN,7,{"goal":"fixture"},WHEN]),
            )]
            .into(),
        );
        assert!(matches!(claim(&mut transport), Err(Error::InvalidReply)));
        assert!(transport.0.is_empty());
    }

    #[test]
    fn positional_heartbeat_blocks_broker_forwarding() {
        let mut transport = Fake([claim_reply(), heartbeat(200, json!(["RUNNING", WHEN]))].into());
        let mut lease = claim(&mut transport).unwrap().unwrap();
        assert_eq!(lease.advance_offline(), Err(Error::InvalidReply));
        assert_eq!(lease.advance_offline(), Err(Error::LeaseLost));
        assert!(transport.0.is_empty());
    }

    #[test]
    fn positional_broker_reply_cannot_reopen_dispatch() {
        let mut transport = Fake(
            [
                claim_reply(),
                running(WHEN),
                rpc(
                    Destination::OfflineBroker,
                    STEP_PATH,
                    200,
                    json!(["WAITING_APPROVAL", ACTION, null, null]),
                ),
            ]
            .into(),
        );
        let mut lease = claim(&mut transport).unwrap().unwrap();
        assert_eq!(lease.advance_offline(), Err(Error::DispatchUnknown));
        assert_eq!(lease.advance_offline(), Err(Error::LeaseLost));
        assert!(transport.0.is_empty());
    }
}
