# T10 Runtime Broker

## Boundary and reuse decisions

Base develop efddf85b93e221ca5ac12ff1658cc066b02fc45b includes the verified T07 corrective PR #22. CI 49074791838 passed gateway, identity and regression. The PR head and merge have identical trees. T06-M02, T07-M01 and T09-M01 remain owner-local checks.

Use the T02 typed request and request-key uniqueness, T03 audit start/receipt/read-back, T04 human session and If-Match endpoint, T06 internal client, T07 call ledger, T08 pinned policy and T09 signed assertion and registry. Persist WAITING_APPROVAL through the existing Store.Decide transaction. The worker may select previously provisioned identifiers. It cannot provide a trusted price, run budget, role, policy version, CLI token or arbitrary execution target.

Use operator-provisioned scoped immutable inputs for tool payloads and quotes. Compare their exact ordered references and amounts with ActionRequest before policy. Expose a typed broker-only action route on the existing private dispatch network. Keep model transport behind the existing provider network, and keep the application DB and evidence volume unavailable to the worker. A registered adapter must have a supported operation and a valid grant. All production entry points must fail closed on missing configuration.

Use a durable action record and a locked dispatch decision to serialize concurrent replay, human revocation and business budget reservation. Recheck the active registry, actor, grant, policy digest, approval expiry, full payload binding and available funds immediately before accepting dispatch. The start marker seals the one-shot approval. A caller may read the existing result but cannot obtain a second dispatch. An uncertain external result stays in review until receipt and read-back are reconciled. Model calls are charged once at the gateway. Non-model actions use the Broker quota ledger.

## Acceptance

Exercise the actual broker handler and PostgreSQL, plus the existing approver route, through the waiting/restart/approval path. Verify zero adapter calls before authorization and one receipt on success. Include denial, modified payload, stale policy, expired/revoked approval, exhausted quota, concurrent callers, uncertain result, model/KB/tool scope, and cross-project isolation. Preserve the existing worker network isolation tests. Use simulated effects and fake CLI. No live login or inference.
