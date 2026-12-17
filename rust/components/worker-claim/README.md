# Rust worker claim · roadmap #05

Adapter Rust untuk API internal yang sudah ada. Tidak mengganti Go API,
PostgreSQL atau worker Python. Tidak ada DB kedua, DDL, login, deployment,
scheduler atau background heartbeat. Entry point: `claim(&mut transport)`
dan `Claim::advance_offline`. Cakupan dispatch hanya simulasi procurement
existing, bukan semua protected tools.

| Langkah | Sumber otoritatif |
|---|---|
| Claim | `POST /api/v1/claims` pada `services/internal/api/runs.go`. Query proyek memakai `FOR UPDATE ... SKIP LOCKED`; transaksi menambah generasi dan mencatat outbox/state. HTTP 409 berarti tak ada grant. |
| Renew | `POST /api/v1/runs/{id}/heartbeat` pada `services/internal/api/approval.go`, dengan header `Lease-Generation`. PostgreSQL memeriksa holder, generasi, dan expiry sebelum memperpanjang. |
| Dispatch | `POST /internal/v1/offline/step` pada `services/internal/broker/offline.go`. `services/internal/broker/execute.go` mengecek generasi/expiry lagi di transaksi dispatch. Renewal di client bukan izin dispatch. |
| Recovery | Jika response hilang atau tak valid, jangan replay. Runtime saat ini punya jalur observe yang hanya baca (`worker/offline_service.py` dan `services/internal/broker/offline.go`). Adapter ini berhenti dengan `DispatchUnknown`, tidak mengimplementasikan rekonsiliasi. |

Grant tidak bisa disalin atau dipindahkan ke transport lain. Adapter tidak
membuat grant dari respons error dan tidak memakai jam lokal sebagai
sumber expiry. Gagal renew menghentikan dispatch. Mode offline bisa
menangani status RUNNING, WAITING_APPROVAL dan STOPPING sesuai batas
Broker. Hanya balasan WAITING_APPROVAL dengan action UUID valid mengizinkan
advance lagi. Handle menyimpan UUID selama hidupnya dan mengirim UUID
tersebut kembali (caller tidak dapat menggantinya). State Broker di luar
allowlist atau ketidaksesuaian UUID memblokir handle. Expiry mengikuti format
Go RFC3339Nano; validasi ini tidak memakai jam lokal sebagai otoritas.
Envelope claim, heartbeat, dan Broker wajib JSON object, bukan array.
Payload Case adalah JSON object opaque, bukan implementasi schema Case.

Integrasi berikutnya: implementasikan transport HTTP tepercaya untuk dua
origin privat, injeksikan autentikasi terpisah API worker/Broker, set
timeout, hard body cap sebelum buffering, dan matikan redirect/retry
otomatis. Jangan mengubah `Transport`/alamat berdasarkan isi case.
Batasi scope dan pastikan Rust observe/reconcile terhubung sebelum
mengganti worker Python. Belum ada integrasi transport atau Compose.

## Bukti

```sh
cargo fmt --all -- --check
cargo test --workspace --locked --offline
cargo clippy --workspace --all-targets --locked --offline -- -D warnings
```

Tes skrip Rust memeriksa satu grant/409 dari dua client, penolakan
generasi lama sebelum call Broker, penolakan Broker setelah renewal
berhasil, dan tidak retry setelah hasil tak tentu. Ini bukan bukti
konkurensi server. Tes existing `TestOfflineRunControl`
(`services/internal/broker/offline_test.go`) mencakup claim kedua 409
dan dispatch generasi lama setelah takeover. Tidak dijalankan pada
PR adapter ini. Gate runtime sebelum rollout: uji dua klien Rust
dengan claim serentak dan expiry/takeover pada PostgreSQL disposable
menggunakan Go API/Broker yang sama. Tidak memerlukan atau mengakses
kredensial produksi.

## Read-only receipt check after unknown dispatch

`Claim::receipt_status(task_id, checkpoint_action_id)` uses the same private
worker API session and lease generation as the claim. Take the task UUID
and optional expected action UUID from the trusted checkpoint, not from
unvalidated Case or model data. A pinned action on the claim cannot be
overridden. No renewal, retry, call to Broker, result write or state change.
Read confirmation does not unblock the existing claim or authorize execution.

This consumes the Go contract from #73 at
`118b96528fe97196a33415458088e12c851b435c` (`services/internal/api/receipt_status.go`).
Go/PostgreSQL owns owner, project, lease, expiry, and exact task/action/receipt
proof. Transport must bind the same worker identity and project, issue one
uncached GET, and enforce size and timeout before buffering. Only
`COMPLETED` with verified IDs is accepted as completion; `NEEDS_REVIEW`
is never safe to replay. An expired or revoked claim read is unavailable.
For recovery across worker restarts, acquire a valid new claim via the
existing authority and retain trusted checkpoint IDs. This crate does not
supply persistence or make that takeover decision.

This branch does not activate the Rust worker. #71 and #73 must land before
integration, and #66 provides the Rust claim type. Rust tests use the exact
Go response shape and a fake transport, not a live server or PostgreSQL.
No authentication wiring or end-to-end Rust recovery is verified here.

### Safety fence for a replacement lease

Generation 1 is the only generation allowed to call advance in this Rust
prototype. A replacement acquired after expiry has generation >1. It
can check Go receipt proof but gets `RecoveryRequired` before making any
heartbeat or Broker POST, even with a completed receipt or no proof.
This sacrifices automatic continuation after takeover, including a crash
before the first dispatch. Existing Go/Python behavior is unchanged.

Assumption for normal operation: the persisted `run_leases` row is not
reset during the lifetime of a run (0006 schema owns the row,
`services/internal/api/runs.go` increments it on conflict, heartbeat
updates only expiry). Rolling back a database snapshot or manually editing
lease rows invalidates this fence. Keep the worker disabled across rollback
or restore until an operator can reconcile durable evidence.

Before enabling this runtime, establish an authoritative, scoped task
assignment available **before** first dispatch; a lost response cannot
supply it. The existing offline Broker derives purchase TaskID internally
and creates the task before dispatch. Do not derive an ID from opaque Case,
enumerate tasks, use the legacy unleased observe response as proof, or
interpret no row as permission to replay. Require durable execution
intent and disposable Go/PostgreSQL + Rust crash/restart acceptance.

## Opt-in OfflineActivation client

Go #77 at `ca174978506a33b8eae4b22906fc6145fcf448e0` introduces the persisted
offline-purchase binding. `Claim::into_offline_activation` consumes the
lease handle. A generation-1 `prepare` sends one prepare-only Broker POST;
the authenticated lease-bound GET selector must confirm the same run/task
binding before `advance` can dispatch. If prepare is lost or the binding
cannot be confirmed, the wrapper stays read-only. There is no fallback to
legacy observe or automatic reprepare/retry.

`receipt_status` reads Go's binding first, then Go's verified proof on
that task, using the same worker session and generation. It accepts no task
ID from callers or opaque Case. A missing binding is NEEDS_REVIEW, not
authorization. Successors cannot prepare/heartbeat/dispatch. Terminal runs
without a claim remain on existing owner/operator readback. The active
Go/Python runtime and the existing legacy Rust adapter default are unchanged.

This client uses the existing transport interfaces. The optional local
implementation below adds no credentials, defaults, DB schema, or runtime wiring.
Go #77 and its #73/#71 dependencies must land before using this client.
The interface tests use pinned wire shapes. The separate [localhost probe](tests/interop/README.md) exercises the optional transport against the exact Go handlers on disposable PostgreSQL.

## Optional same-host HTTP transport

`loopback-http` is a non-default Cargo feature, not a selected runtime.
`LoopbackWorkerHttp::open` takes two distinct approved local socket addresses,
an expected project UUID, a worker grant and a separate Broker token. It
uses Go's existing one-time session bootstrap and accepts only the
`offline-worker` worker role in that project. It does not auto-refresh or
retry an expired session. No secret is read from files or the environment.

The transport opens direct single-use HTTP/1 connections with Hyper, only
to 127.0.0.1 or ::1. It accepts exact method/path/header/body combinations,
keeps worker and Broker auth separate, and rejects the legacy Broker
observe payload and replacement-generation writes. No DNS, proxy,
redirect, cache or retry. Header limits and a bounded streamed body apply
to error responses too. One deadline spans connect through complete response
(5s API, 10s Broker). Errors are redacted.

Local sockets are not authenticated peer identities. Use only a trusted,
isolated same-host network namespace with operator-approved listeners.
The active Compose worker uses service DNS on separate containers, so this
transport must not be wired there without a separately approved authenticated
transport. No changes to the Go/Python defaults, credentials, Compose, or deploy.

Run both feature and base Rust checks. The explicit-feature checks are:

```sh
cargo fmt --all -- --check
cargo test --workspace --all-features --locked --offline
cargo clippy --workspace --all-targets --all-features --locked --offline -- -D warnings
```

The Go interop fixture exercises this opt-in transport over disposable
loopback with synthetic credentials, not a live system.
