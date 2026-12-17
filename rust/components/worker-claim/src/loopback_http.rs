//! Explicit same-host transport for the offline worker. No runtime wiring.
use crate::receipt_status::ReceiptTransport;
use crate::{Destination, Response, Transport, TransportError, json_object, uuid, wire_time};
use bytes::Bytes;
use http_body_util::{BodyExt, Full};
use hyper::client::conn::http1;
use hyper::header::{AUTHORIZATION, CONNECTION, CONTENT_TYPE, HOST, HeaderName, HeaderValue};
use hyper::{Method, Request};
use hyper_util::rt::TokioIo;
use serde::Deserialize;
use std::{
    net::{Ipv4Addr, Ipv6Addr, SocketAddr},
    time::Duration,
};
use tokio::net::TcpStream;
use tokio::runtime::{Builder, Handle, Runtime};

const BROKER_STEP: &str = "/internal/v1/offline/step";
const SESSION: &str = "/api/v1/session";
const CLAIMS: &str = "/api/v1/claims";
const RUNS: &str = "/api/v1/runs/";
const SMALL: usize = 4096;
const CONTROL: usize = 262_144;
const LEASE_GENERATION: HeaderName = HeaderName::from_static("lease-generation");

/// Privileged caller supplies approved same-host endpoints. Construction
/// rejects wildcard, shared socket/port, noncanonical loopback IPs and zero port.
#[derive(Clone, Copy)]
pub struct LoopbackEndpoints {
    api: SocketAddr,
    broker: SocketAddr,
}

impl LoopbackEndpoints {
    pub fn new(api: SocketAddr, broker: SocketAddr) -> Result<Self, TransportError> {
        fn local(addr: SocketAddr) -> bool {
            addr.port() != 0
                && match addr {
                    SocketAddr::V4(a) => *a.ip() == Ipv4Addr::LOCALHOST,
                    SocketAddr::V6(a) => {
                        *a.ip() == Ipv6Addr::LOCALHOST && a.flowinfo() == 0 && a.scope_id() == 0
                    }
                }
        }
        if !local(api) || !local(broker) || api.port() == broker.port() {
            return Err(TransportError);
        }
        Ok(Self { api, broker })
    }
}

/// Construct explicitly in a synchronous worker. No instance is created by
/// the normal stack. The grant is never retained for implicit reauthentication.
pub struct LoopbackWorkerHttp {
    runtime: Runtime,
    endpoints: LoopbackEndpoints,
    api_session: HeaderValue,
    broker_token: HeaderValue,
    timeout: Timeouts,
}

#[derive(Clone, Copy)]
struct Timeouts {
    api: Duration,
    broker: Duration,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Session {
    token: String,
    expires_at: String,
    actor: String,
    project: String,
    role: String,
}

impl LoopbackWorkerHttp {
    /// Exchange a project worker grant once using the Go session contract. No
    /// ambient credentials are read. The two inputs must be separate secrets.
    pub fn open(
        endpoints: LoopbackEndpoints,
        project: &str,
        worker_grant: &str,
        broker_token: &str,
    ) -> Result<Self, TransportError> {
        Self::open_with_timeout(
            endpoints,
            project,
            worker_grant,
            broker_token,
            Timeouts {
                api: Duration::from_secs(5),
                broker: Duration::from_secs(10),
            },
        )
    }

    fn open_with_timeout(
        endpoints: LoopbackEndpoints,
        project: &str,
        worker_grant: &str,
        broker_token: &str,
        timeout: Timeouts,
    ) -> Result<Self, TransportError> {
        if !uuid(project) || worker_grant == broker_token || Handle::try_current().is_ok() {
            return Err(TransportError);
        }
        let grant = bearer(worker_grant)?;
        let broker_token = bearer(broker_token)?;
        let runtime = Builder::new_current_thread()
            .enable_io()
            .enable_time()
            .build()
            .map_err(|_| TransportError)?;
        let response = send(
            &runtime,
            endpoints.api,
            RequestArgs {
                method: Method::POST,
                path: SESSION,
                authorization: &grant,
                extra: None,
                body: None,
                max_body: SMALL,
                deadline: timeout.api,
            },
        )?;
        if response.status != 201 {
            return Err(TransportError);
        }
        let session: Session = json_object(&response.body).ok_or(TransportError)?;
        if session.actor != "offline-worker"
            || session.project != project
            || session.role != "worker"
            || !wire_time(&session.expires_at)
        {
            return Err(TransportError);
        }
        let api_session = bearer(&session.token)?;
        if api_session == grant || api_session == broker_token {
            return Err(TransportError);
        }
        Ok(Self {
            runtime,
            endpoints,
            api_session,
            broker_token,
            timeout,
        })
    }
}

fn bearer(token: &str) -> Result<HeaderValue, TransportError> {
    if token.len() != 64
        || !token
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return Err(TransportError);
    }
    let mut header =
        HeaderValue::try_from(format!("Bearer {token}")).map_err(|_| TransportError)?;
    header.set_sensitive(true);
    Ok(header)
}

fn generation(headers: &[(&str, &str)]) -> Result<HeaderValue, TransportError> {
    let [("Lease-Generation", raw)] = headers else {
        return Err(TransportError);
    };
    let epoch = raw.parse::<i64>().map_err(|_| TransportError)?;
    if epoch < 1 || epoch.to_string() != *raw {
        return Err(TransportError);
    }
    HeaderValue::from_str(raw).map_err(|_| TransportError)
}

/// Only accept literal paths already recognized by the existing wire contract.
fn run_tail(path: &str) -> Option<&str> {
    let (run, tail) = path.strip_prefix(RUNS)?.split_once('/')?;
    uuid(run).then_some(tail)
}

fn receipt_read(path: &str) -> bool {
    match run_tail(path) {
        Some("offline-activation") => true,
        Some(tail) => tail
            .strip_prefix("tasks/")
            .and_then(|s| s.strip_suffix("/receipt-status"))
            .is_some_and(uuid),
        None => false,
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct BrokerRequest {
    run_id: String,
    generation: i64,
    action_id: String,
    observe: bool,
    #[serde(default)]
    prepare: bool,
}

fn broker_payload(bytes: &[u8]) -> bool {
    if !(1..=SMALL).contains(&bytes.len()) {
        return false;
    }
    json_object::<BrokerRequest>(bytes).is_some_and(|v| {
        uuid(&v.run_id)
            && v.generation == 1
            && !v.observe
            && (v.action_id.is_empty() || (!v.prepare && uuid(&v.action_id)))
    })
}

impl Transport for LoopbackWorkerHttp {
    fn post(
        &mut self,
        destination: Destination,
        path: &str,
        headers: &[(&str, &str)],
        body: Option<&[u8]>,
        max: usize,
    ) -> Result<Response, TransportError> {
        let (addr, auth, extra, deadline) = match destination {
            Destination::Api if body.is_none() && (1..=CONTROL).contains(&max) => {
                let extra = match path {
                    CLAIMS if headers.is_empty() => None,
                    path if run_tail(path) == Some("heartbeat") => {
                        Some((LEASE_GENERATION, generation(headers)?))
                    }
                    _ => return Err(TransportError),
                };
                (
                    self.endpoints.api,
                    &self.api_session,
                    extra,
                    self.timeout.api,
                )
            }
            Destination::OfflineBroker
                if path == BROKER_STEP
                    && headers == [("Content-Type", "application/json")]
                    && body.is_some_and(broker_payload)
                    && (1..=SMALL).contains(&max) =>
            {
                (
                    self.endpoints.broker,
                    &self.broker_token,
                    Some((CONTENT_TYPE, HeaderValue::from_static("application/json"))),
                    self.timeout.broker,
                )
            }
            _ => return Err(TransportError),
        };
        send(
            &self.runtime,
            addr,
            RequestArgs {
                method: Method::POST,
                path,
                authorization: auth,
                extra,
                body,
                max_body: max,
                deadline,
            },
        )
    }
}

impl ReceiptTransport for LoopbackWorkerHttp {
    fn get_worker_api(
        &mut self,
        path: &str,
        headers: &[(&str, &str)],
        max: usize,
    ) -> Result<Response, TransportError> {
        if !receipt_read(path) || !(1..=SMALL).contains(&max) {
            return Err(TransportError);
        }
        send(
            &self.runtime,
            self.endpoints.api,
            RequestArgs {
                method: Method::GET,
                path,
                authorization: &self.api_session,
                extra: Some((LEASE_GENERATION, generation(headers)?)),
                body: None,
                max_body: max,
                deadline: self.timeout.api,
            },
        )
    }
}

struct RequestArgs<'a> {
    method: Method,
    path: &'a str,
    authorization: &'a HeaderValue,
    extra: Option<(HeaderName, HeaderValue)>,
    body: Option<&'a [u8]>,
    max_body: usize,
    deadline: Duration,
}

struct ConnectionTask(tokio::task::JoinHandle<()>);
impl Drop for ConnectionTask {
    fn drop(&mut self) {
        self.0.abort();
    }
}

fn send(
    runtime: &Runtime,
    addr: SocketAddr,
    args: RequestArgs<'_>,
) -> Result<Response, TransportError> {
    if Handle::try_current().is_ok() {
        return Err(TransportError);
    }
    let mut req = Request::builder()
        .method(args.method)
        .uri(args.path)
        .header(HOST, addr.to_string())
        .header(AUTHORIZATION, args.authorization.clone())
        .header(CONNECTION, "close")
        .header("Cache-Control", "no-store");
    if let Some((k, v)) = args.extra {
        req = req.header(k, v);
    }
    let req = req
        .body(Full::new(Bytes::copy_from_slice(
            args.body.unwrap_or_default(),
        )))
        .map_err(|_| TransportError)?;
    runtime.block_on(async {
        tokio::time::timeout(args.deadline, async {
            let stream = TcpStream::connect(addr).await.map_err(|_| TransportError)?;
            // Direct single-use HTTP/1. No URL proxy, pool, redirect or retry implementation.
            let (mut sender, conn) = http1::Builder::new()
                .max_headers(24)
                .max_buf_size(8192)
                .handshake(TokioIo::new(stream))
                .await
                .map_err(|_| TransportError)?;
            let _conn = ConnectionTask(tokio::spawn(async move {
                let _ = conn.await;
            }));
            let response = sender.send_request(req).await.map_err(|_| TransportError)?;
            let status = response.status().as_u16();
            let mut body = response.into_body();
            let mut bytes = Vec::new();
            while let Some(frame) = body.frame().await {
                let frame = frame.map_err(|_| TransportError)?;
                let chunk = frame.into_data().map_err(|_| TransportError)?;
                if chunk.len() > args.max_body - bytes.len() {
                    return Err(TransportError);
                }
                bytes.extend_from_slice(&chunk);
            }
            Ok(Response {
                status,
                body: bytes,
            })
        })
        .await
        .map_err(|_| TransportError)?
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Read, Write};
    use std::net::{TcpListener, TcpStream as BlockingStream};
    use std::thread;
    use std::time::Instant;

    const GRANT: &str = "1111111111111111111111111111111111111111111111111111111111111111";
    const SESSION_TOKEN: &str = "2222222222222222222222222222222222222222222222222222222222222222";
    const BROKER_TOKEN: &str = "3333333333333333333333333333333333333333333333333333333333333333";
    const PROJECT: &str = "92c82236-cdcb-4535-b10e-1ea6fa552203";
    const RUN: &str = "92c82236-cdcb-4535-b10e-1ea6fa552204";

    fn broker_body() -> Vec<u8> {
        serde_json::json!({"run_id":RUN,"generation":1,"action_id":"","observe":false})
            .to_string()
            .into_bytes()
    }

    fn listener() -> TcpListener {
        let l = TcpListener::bind("127.0.0.1:0").unwrap();
        l.set_nonblocking(true).unwrap();
        l
    }
    fn request(listener: &TcpListener) -> (BlockingStream, String) {
        let until = Instant::now() + Duration::from_secs(2);
        let mut socket = loop {
            match listener.accept() {
                Ok((s, _)) => break s,
                Err(e) if e.kind() == std::io::ErrorKind::WouldBlock && Instant::now() < until => {
                    thread::sleep(Duration::from_millis(2));
                }
                Err(e) => panic!("synthetic HTTP accept failed: {}", e.kind()),
            }
        };
        socket
            .set_read_timeout(Some(Duration::from_secs(2)))
            .unwrap();
        socket
            .set_write_timeout(Some(Duration::from_secs(2)))
            .unwrap();
        let mut bytes = Vec::new();
        let mut one = [0];
        while !bytes.ends_with(b"\r\n\r\n") {
            assert!(bytes.len() < 8192);
            socket.read_exact(&mut one).unwrap();
            bytes.push(one[0]);
        }
        let header = String::from_utf8(bytes).unwrap();
        let lower = header.to_ascii_lowercase();
        let n = lower
            .lines()
            .find_map(|v| v.strip_prefix("content-length: "))
            .map(|v| v.parse().unwrap())
            .unwrap_or(0);
        assert!(n <= SMALL);
        let mut body = vec![0; n];
        socket.read_exact(&mut body).unwrap();
        (socket, header)
    }
    fn reply(socket: &mut BlockingStream, code: &str, body: &str) {
        write!(
            socket,
            "HTTP/1.1 {code}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
            body.len()
        )
        .unwrap();
    }
    fn expect(head: &str, method: &str, path: &str, token: &str) {
        assert!(head.starts_with(&format!("{method} {path} HTTP/1.1\r\n")));
        assert!(head.contains(&format!("authorization: Bearer {token}\r\n")));
        assert_eq!(
            head.to_ascii_lowercase().matches("authorization:").count(),
            1
        );
    }
    fn bootstrap(api: &TcpListener, role: &str, project: &str) {
        let (mut socket, header) = request(api);
        expect(&header, "POST", SESSION, GRANT);
        let body = serde_json::json!({"project":project,"role":role,"actor":"offline-worker",
            "token":SESSION_TOKEN,"expires_at":"2026-12-17T12:40:56Z"});
        reply(&mut socket, "201 Created", &body.to_string());
    }
    fn open(
        api: &TcpListener,
        broker: &TcpListener,
        timeout: Duration,
    ) -> Result<LoopbackWorkerHttp, TransportError> {
        LoopbackWorkerHttp::open_with_timeout(
            LoopbackEndpoints::new(api.local_addr().unwrap(), broker.local_addr().unwrap())
                .unwrap(),
            PROJECT,
            GRANT,
            BROKER_TOKEN,
            Timeouts {
                api: timeout,
                broker: timeout,
            },
        )
    }

    #[test]
    fn isolated_credentials_fixed_destinations_and_no_redirect_follow() {
        let api = listener();
        let broker = listener();
        let trap = listener();
        let api_worker = api.try_clone().unwrap();
        let broker_worker = broker.try_clone().unwrap();
        let trap_addr = trap.local_addr().unwrap();
        let api_thread = thread::spawn(move || {
            bootstrap(&api_worker, "worker", PROJECT);
            let (mut socket, header) = request(&api_worker);
            expect(
                &header,
                "GET",
                &format!("{RUNS}{RUN}/offline-activation"),
                SESSION_TOKEN,
            );
            assert!(header.contains("lease-generation: 1\r\n"));
            reply(&mut socket, "200 OK", "{}");
        });
        let broker_thread = thread::spawn(move || {
            let (mut socket, header) = request(&broker_worker);
            expect(&header, "POST", BROKER_STEP, BROKER_TOKEN);
            write!(socket,"HTTP/1.1 307 Temporary Redirect\r\nLocation: http://{trap_addr}/capture\r\nContent-Length: 0\r\nConnection: close\r\n\r\n").unwrap();
        });
        let mut transport = open(&api, &broker, Duration::from_secs(2)).unwrap();
        for path in [
            "http://127.0.0.1:9/api/v1/claims",
            "//evil/api/v1/claims",
            "/api/v1/claims?x=1",
            "/api/v1/../v1/claims",
            SESSION,
        ] {
            assert!(
                transport
                    .post(Destination::Api, path, &[], None, SMALL)
                    .is_err()
            );
        }
        assert!(
            transport
                .post(Destination::Api, BROKER_STEP, &[], None, SMALL)
                .is_err()
        );
        assert!(
            transport
                .post(Destination::OfflineBroker, CLAIMS, &[], None, SMALL)
                .is_err()
        );
        assert!(
            transport
                .post(
                    Destination::OfflineBroker,
                    BROKER_STEP,
                    &[("Authorization", "injected")],
                    Some(&broker_body()),
                    SMALL
                )
                .is_err()
        );
        for bad in [
            serde_json::json!({"run_id":RUN,"generation":2,"action_id":"","observe":false}),
            serde_json::json!({"run_id":RUN,"generation":1,"action_id":"","observe":true}),
            serde_json::json!({"run_id":RUN,"generation":1,"action_id":RUN,"observe":false,"prepare":true}),
            serde_json::json!({"run_id":RUN,"generation":1,"action_id":"","observe":false,"extra":true}),
        ] {
            assert!(
                transport
                    .post(
                        Destination::OfflineBroker,
                        BROKER_STEP,
                        &[("Content-Type", "application/json")],
                        Some(bad.to_string().as_bytes()),
                        SMALL
                    )
                    .is_err()
            );
        }
        let path = format!("{RUNS}{RUN}/offline-activation");
        for bad in [
            "+1",
            "01",
            "1\r\ninjected",
            "0",
            "-1",
            "9223372036854775808",
        ] {
            assert!(
                transport
                    .get_worker_api(&path, &[("Lease-Generation", bad)], SMALL)
                    .is_err()
            );
        }
        assert!(
            transport
                .get_worker_api(
                    &format!("{RUNS}{RUN}/tasks/../receipt-status"),
                    &[("Lease-Generation", "1")],
                    SMALL
                )
                .is_err()
        );
        assert_eq!(
            transport
                .post(
                    Destination::OfflineBroker,
                    BROKER_STEP,
                    &[("Content-Type", "application/json")],
                    Some(&broker_body()),
                    SMALL
                )
                .unwrap()
                .status,
            307
        );
        assert_eq!(
            transport
                .get_worker_api(&path, &[("Lease-Generation", "1")], SMALL)
                .unwrap()
                .status,
            200
        );
        api_thread.join().unwrap();
        broker_thread.join().unwrap();
        assert!(trap.accept().is_err() && api.accept().is_err() && broker.accept().is_err());
    }

    #[test]
    fn refused_roles_projects_credentials_and_nonlocal_endpoints_fail_closed() {
        let api = listener();
        let broker = listener();
        let local = api.local_addr().unwrap();
        for other in ["0.0.0.0:7", "127.0.0.2:7", "127.0.0.1:0", "192.0.2.1:7"] {
            assert!(LoopbackEndpoints::new(local, other.parse().unwrap()).is_err());
        }
        assert!(LoopbackEndpoints::new(local, local).is_err());
        assert!(
            LoopbackWorkerHttp::open(
                LoopbackEndpoints::new(local, broker.local_addr().unwrap()).unwrap(),
                PROJECT,
                GRANT,
                GRANT,
            )
            .is_err()
        );
        for (role, project) in [("owner", PROJECT), ("worker", RUN)] {
            let l = api.try_clone().unwrap();
            let t = thread::spawn(move || bootstrap(&l, role, project));
            assert!(open(&api, &broker, Duration::from_secs(2)).is_err());
            t.join().unwrap();
        }
        assert!(broker.accept().is_err());
    }

    #[test]
    fn uncertain_connection_never_retries_resends_or_reauthenticates() {
        let api = listener();
        let broker = listener();
        let a = api.try_clone().unwrap();
        let b = broker.try_clone().unwrap();
        let t = thread::spawn(move || {
            bootstrap(&a, "worker", PROJECT);
            let (mut api_socket, header) = request(&a);
            expect(&header, "POST", CLAIMS, SESSION_TOKEN);
            reply(&mut api_socket, "401 Unauthorized", "");
            let (socket, header) = request(&b);
            expect(&header, "POST", BROKER_STEP, BROKER_TOKEN);
            drop(socket);
        });
        let mut transport = open(&api, &broker, Duration::from_secs(2)).unwrap();
        assert_eq!(
            transport
                .post(Destination::Api, CLAIMS, &[], None, SMALL)
                .unwrap()
                .status,
            401
        );
        assert!(
            transport
                .post(
                    Destination::OfflineBroker,
                    BROKER_STEP,
                    &[("Content-Type", "application/json")],
                    Some(&broker_body()),
                    SMALL
                )
                .is_err()
        );
        t.join().unwrap();
        assert!(api.accept().is_err() && broker.accept().is_err());
    }

    #[test]
    fn oversized_headers_error_bodies_and_incomplete_streams_fail_closed() {
        let api = listener();
        let broker = listener();
        let a = api.try_clone().unwrap();
        let t = thread::spawn(move || {
            bootstrap(&a, "worker", PROJECT);
            let (mut socket, _) = request(&a);
            socket.write_all(b"HTTP/1.1 500 Error\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nabcde\r\n0\r\n\r\n").unwrap();
            let (mut socket, _) = request(&a);
            let headers = (0..30)
                .map(|i| format!("X-Synthetic-{i}: test\r\n"))
                .collect::<Vec<_>>()
                .join("");
            write!(
                socket,
                "HTTP/1.1 200 OK\r\n{headers}Content-Length: 0\r\n\r\n"
            )
            .unwrap();
            let (mut socket, _) = request(&a);
            socket
                .write_all(b"HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\na")
                .unwrap();
            thread::sleep(Duration::from_millis(750));
            let _ = socket.write_all(b"bc");
        });
        let mut transport = open(&api, &broker, Duration::from_millis(150)).unwrap();
        assert!(
            transport
                .post(Destination::Api, CLAIMS, &[], None, 4)
                .is_err()
        );
        assert!(
            transport
                .post(Destination::Api, CLAIMS, &[], None, SMALL)
                .is_err()
        );
        let begin = Instant::now();
        assert!(
            transport
                .post(Destination::Api, CLAIMS, &[], None, SMALL)
                .is_err()
        );
        assert!(begin.elapsed() < Duration::from_millis(700));
        t.join().unwrap();
    }
}
