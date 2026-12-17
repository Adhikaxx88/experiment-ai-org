# Rust/Go activation smoke test

These are test-only artifacts. The Go patch is **not** applied by Rust CI,
and is not part of the Go product or this branch's parent. It applies only
to a disposable checkout of #77 at
`ca174978506a33b8eae4b22906fc6145fcf448e0` (schema 0027). The Rust crate
under test is the current PR's `rust/components/worker-claim`.

Requirements: Rust 1.90, Go 1.26, local PostgreSQL 16 with pgvector
and btree_gist, and Python 3.12 with the Go checkout's migration dependency
group. Pre-stage the pinned Cargo/Go dependencies. Never target a user or
production database. Use a loopback-only disposable database migrated to
0027, and the existing Broker test harness's `t07_test_cluster` nonce
guard (a freshly created `public.t07_test_cluster(nonce text NOT NULL)`
matching `NUSA_T10_TEST_NONCE`). Use freshly generated test sessions only.
No credentials are written to logs or passed in process arguments.

From the Rust component, point `GO_FIXTURE_DIR` at the isolated Go
checkout at the revision above (verify its SHA before applying the patch).
For offline Rust dependencies and the usual fresh disposable PostgreSQL
test environment, run:

```sh
rust="$PWD"
git -C "$GO_FIXTURE_DIR" apply --check "$rust/tests/interop/go-fixture.patch"
git -C "$GO_FIXTURE_DIR" apply "$rust/tests/interop/go-fixture.patch"
mkdir -p examples
cp tests/interop/loopback_probe.rs examples/loopback_probe.rs
cargo build --locked --offline --features loopback-http --example loopback_probe
export NUSA_RUST_ACTIVATION_PROBE="$rust/target/debug/examples/loopback_probe"
cd "$GO_FIXTURE_DIR/services"
go test -race -count=1 -v -run '^TestRustActivation(Wire|TerminalProof)$' ./internal/broker
```

Run in temporary checkouts. Remove the untracked `examples/` copy with
the test checkout afterward. Verify both named tests report PASS, not
SKIP. The fixture binds real Go API and Broker handlers to local ephemeral
ports. Rust receives random synthetic worker grant and Broker token
via stdin. The worker uses the actual opt-in Hyper loopback transport and
bootstraps with Go POST /api/v1/session. No shell/curl calls. This is an
isolated test, not deployment or cross-container auth validation.

- **Wire:** drop the already-committed prepare reply. First worker and
  replacement use the selector and proof GET only. Exactly one saved
  binding and zero actions, orders or receipts; no second Broker POST.
- **TerminalProof:** after ordinary Go approval, drop the completed
  dispatch reply. Rust recovers the verified receipt with its still-live
  lease and pinned action. No redispatch. The terminal run cannot be
  claimed again; one order and one receipt remain.

Scope: one offline synthetic purchase contract. No Compose, deployed
authentication or network, paid providers, restore, or production rollout.
