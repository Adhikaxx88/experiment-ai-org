# T421 · Playbook admission
Rust component version 0.1.0. Offline eligibility for one read-only advisory
playbook revision. No persistence despite the branch name, no network, no
secrets, no prompts or model answers. No policy or KB mutations.

## Reuse and limits
T17 already separates governance proposals and active changes and evaluates
project-scoped regression and holdout checks
(`services/internal/governance/{lifecycle,review}.go`). Reuse that separation.
This component does not evaluate or promote a T17 proposal and does not modify
KB retrieval (`services/internal/broker/knowledge_test.go`). It checks the
metadata of a reviewed, versioned advisory artifact before consumption.

The trusted caller resolves the current project and exact domain from the
authorized request, and the current immutable revision from the playbook store
in a consistent snapshot. It authenticates proof and reviewer provenance,
ensures the evaluator ran the applicable required checks, verifies reviewer
permission, determines safety outside the model, and supplies the trusted time.
IDs are opaque identifiers, not artifact contents. Do not let the caller swap
project/domain/edition after this check. Change the revision for any change to
artifact or classification. Re-evaluate on access; an earlier result does not
survive revocation. Success never authorizes policy, tool or business effects.

Run within this crate:
```sh
cargo fmt --all -- --check
cargo test --locked --offline
cargo clippy --all-targets --locked --offline -- -D warnings
cargo build --release --locked --offline
```
