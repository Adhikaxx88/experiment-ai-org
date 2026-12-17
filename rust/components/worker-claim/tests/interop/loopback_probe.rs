use nusa_worker_claim::loopback_http::{LoopbackEndpoints, LoopbackWorkerHttp};
use nusa_worker_claim::offline_activation::ActivationError;
use nusa_worker_claim::receipt_status::ReceiptStatus;
use nusa_worker_claim::{BrokerState, Error, claim};
use std::{io::Read, net::SocketAddr};

fn local_origin(raw: &str) -> SocketAddr {
    raw.strip_prefix("http://").unwrap().parse().unwrap()
}

fn main() {
    let mut args = String::new();
    std::io::stdin().read_to_string(&mut args).unwrap();
    let mut lines = args.lines();
    let endpoints = LoopbackEndpoints::new(
        local_origin(lines.next().unwrap()),
        local_origin(lines.next().unwrap()),
    )
    .unwrap();
    let grant = lines.next().unwrap();
    let broker = lines.next().unwrap();
    let project = lines.next().unwrap();
    let mode = lines.next().unwrap();
    let mut wire = LoopbackWorkerHttp::open(endpoints, project, grant, broker).unwrap();
    let mut worker = claim(&mut wire).unwrap().unwrap().into_offline_activation();
    match mode {
        "lost-prepare" => {
            assert_eq!(worker.prepare(), Err(ActivationError::PrepareUnknown));
            assert_eq!(worker.prepare(), Err(ActivationError::RecoveryOnly));
        }
        "successor" => assert_eq!(worker.prepare(), Err(ActivationError::RecoveryOnly)),
        "lost-dispatch" => {
            worker.prepare().unwrap();
            let pending = worker.advance().unwrap();
            assert_eq!(pending.state, BrokerState::WaitingApproval);
            assert_eq!(
                worker.advance(),
                Err(ActivationError::Advance(Error::DispatchUnknown))
            );
            let ReceiptStatus::Completed {
                action_id,
                receipt_id,
            } = worker.receipt_status().unwrap()
            else {
                panic!("expected exact Go proof");
            };
            assert_eq!(action_id, pending.action_id);
            println!("{receipt_id}");
            assert_eq!(
                worker.advance(),
                Err(ActivationError::NotAuthorizedToAdvance)
            );
            return;
        }
        _ => panic!("unknown fixture mode"),
    }
    assert_eq!(worker.receipt_status(), Ok(ReceiptStatus::NeedsReview));
    assert_eq!(
        worker.advance(),
        Err(ActivationError::NotAuthorizedToAdvance)
    );
}
