use nusa_worker_claim::offline_activation::ActivationError;
use nusa_worker_claim::receipt_status::{ReceiptStatus, ReceiptTransport};
use nusa_worker_claim::{
    BrokerState, Destination, Error, Response, Transport, TransportError, claim,
};
use std::io::{Read, Write};
use std::process::{Command, Stdio};

struct Loopback {
    api: String,
    broker: String,
    session: String,
    broker_token: String,
}
impl Loopback {
    fn send(
        &mut self,
        dest: Destination,
        method: &str,
        path: &str,
        headers: &[(&str, &str)],
        body: Option<&[u8]>,
        max: usize,
    ) -> Result<Response, TransportError> {
        let (origin, token) = match dest {
            Destination::Api => (&self.api, &self.session),
            Destination::OfflineBroker => (&self.broker, &self.broker_token),
        };
        assert!(
            origin
                .strip_prefix("http://127.0.0.1:")
                .and_then(|p| p.parse::<u16>().ok())
                .is_some()
        );
        assert!(
            token
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'_' | b'-' | b'.'))
        );
        let mut command = Command::new("curl");
        command.env_clear().args([
            "-q",
            "-fS",
            "--silent",
            "--show-error",
            "--noproxy",
            "*",
            "--max-time",
            "4",
            "--max-filesize",
            &max.to_string(),
            "--request",
            method,
            "--write-out",
            "%{http_code}",
            "--config",
            "-",
            &format!("{origin}{path}"),
        ]);
        for (k, v) in headers {
            command.args(["--header", &format!("{k}: {v}")]);
        }
        if let Some(bytes) = body {
            command.args(["--data-binary", std::str::from_utf8(bytes).unwrap()]);
        }
        let mut child = command
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| TransportError)?;
        writeln!(
            child.stdin.take().unwrap(),
            "header = \"Authorization: Bearer {token}\""
        )
        .map_err(|_| TransportError)?;
        let out = child.wait_with_output().map_err(|_| TransportError)?;
        if !out.status.success() || out.stdout.len() < 3 {
            return Err(TransportError);
        }
        let (body, status) = out.stdout.split_at(out.stdout.len() - 3);
        let status = std::str::from_utf8(status)
            .ok()
            .and_then(|v| v.parse().ok())
            .ok_or(TransportError)?;
        Ok(Response {
            status,
            body: body.to_vec(),
        })
    }
}
impl Transport for Loopback {
    fn post(
        &mut self,
        d: Destination,
        p: &str,
        h: &[(&str, &str)],
        b: Option<&[u8]>,
        m: usize,
    ) -> Result<Response, TransportError> {
        self.send(d, "POST", p, h, b, m)
    }
}
impl ReceiptTransport for Loopback {
    fn get_worker_api(
        &mut self,
        p: &str,
        h: &[(&str, &str)],
        m: usize,
    ) -> Result<Response, TransportError> {
        self.send(Destination::Api, "GET", p, h, None, m)
    }
}
fn main() {
    let mut args = String::new();
    std::io::stdin().read_to_string(&mut args).unwrap();
    let mut lines = args.lines();
    let mut wire = Loopback {
        api: lines.next().unwrap().into(),
        broker: lines.next().unwrap().into(),
        session: lines.next().unwrap().into(),
        broker_token: lines.next().unwrap().into(),
    };
    let mode = lines.next().unwrap();
    let mut worker = claim(&mut wire).unwrap().unwrap().into_offline_activation();
    if mode == "lost-prepare" {
        assert_eq!(worker.prepare(), Err(ActivationError::PrepareUnknown));
        assert_eq!(worker.prepare(), Err(ActivationError::RecoveryOnly));
    } else if mode == "successor" {
        assert_eq!(worker.prepare(), Err(ActivationError::RecoveryOnly));
    } else if mode == "lost-dispatch" {
        worker.prepare().unwrap();
        let pending = worker.advance().unwrap();
        assert_eq!(pending.state, BrokerState::WaitingApproval);
        assert_eq!(
            worker.advance(),
            Err(ActivationError::Advance(Error::DispatchUnknown))
        );
        let proof = worker.receipt_status().unwrap();
        let ReceiptStatus::Completed {
            action_id,
            receipt_id,
        } = proof
        else {
            panic!("expected exact Go proof");
        };
        assert_eq!(action_id, pending.action_id);
        assert_eq!(receipt_id.len(), 36);
        println!("{receipt_id}");
        assert_eq!(
            worker.advance(),
            Err(ActivationError::NotAuthorizedToAdvance)
        );
        return;
    } else {
        panic!("invalid fixture mode");
    }
    assert_eq!(worker.receipt_status(), Ok(ReceiptStatus::NeedsReview));
    assert_eq!(
        worker.advance(),
        Err(ActivationError::NotAuthorizedToAdvance)
    );
}
