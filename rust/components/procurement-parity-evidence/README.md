# #06 · Procurement parity evidence assertions

`assert_parity("procurement", observations)` checks typed observations.
Offline tests exercise assertions only, not a real Rust workflow.

Sources: `services/internal/broker/service_test.go` uses case `procurement`.
`TestProtectedOrder` verifies 20 black chairs for USD 800, held approval after
restart, rejection of 79999 edited cents, and four concurrent submissions.
`TestReconcileOnlyAfterIndependentReadback` uses a separate USD 100 case for
receipt loss. The assertion contract intentionally uses USD 800 for both runs
of the future Rust acceptance. It does not claim Go exercised the USD 800 fault.

Collect independent observations in two isolated runs and in this exact order:

| Phase | State | Orders / receipts | Total adapter calls |
|---|---|---|---|
| Preapproval | WAITING_APPROVAL | 0 / 0 | 0 |
| EditedPayloadDenied | REJECTED | 0 / 0 | 0 |
| ApprovedConcurrent | COMPLETED | 1 / 1 | 1 |
| ReceiptLost | NEEDS_REVIEW | 1 / 0 | 1 |
| RetryBlocked | NEEDS_REVIEW | 1 / 0 | 1 |
| Reconciled | COMPLETED | 1 / 1 | 1 |
| ReconcileReplay | COMPLETED | 1 / 1 | 1 |

Future collector uses a disposable DB and independently reads counts, exact
order contents and binding of receipt/action/order. Verify waiting across
restart, changed amount denied, four overlapping clients, actual adapter
invocations (including calls that deduplicated), independent readback on
reconcile, and ordinary retry denial before reconciliation. Do not infer
invocations from row count. Checker validates values, not collector honesty.

`tests/e2e/procurement_ui.py` and `procurement_wave.py` drive the existing
Go/Python path. Rust Leptos preview is read-only; api-ingress only preflights
bodies, scheduler is in-memory, postgres-read reads project/run only, and
approval-intent only compares facts. No Rust execution, independent collector,
or full parity is proved. No service, secret, live provider, or database access.

    cargo test --locked --offline
