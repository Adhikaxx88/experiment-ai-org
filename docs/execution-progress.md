# Execution progress T10–T24

## Current task

| Field | State |
| --- | --- |
| Current task | T10 Runtime Broker |
| Dependency status | T03, T07, T08 and T09 merged. T07 corrective PR [#22](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/22) merged to develop at efddf85b93e221ca5ac12ff1658cc066b02fc45b. |
| Automated test evidence | [CI 49074791838](https://github.com/Adhikaxx88/Nusa-AI-Organization/actions/runs/49074791838) succeeded for gateway, identity and regression at 3ef4bccd3df2b6e1ff99059e456eef4213ee304e. Merge has zero changed files against tested candidate. |
| Branch | feature/T10-runtime-broker |
| Status | Design and reuse recorded. Implementation in progress. |
| PR / T10 head / merge | PR pending. Resolve branch head. Merge pending. |
| Manual verification | See [manual verification](manual-verification.md). |
| Next | T11 after T10 automated gates and merge. |
| Resume | Inspect the current branch, its PR and latest develop. Use [T10 design](../services/internal/broker/DESIGN.md). |

## Historical T07 recovery checkpoint

| Field | Current evidence |
| --- | --- |
| Current task | T07 quota provisioning and restart reconciliation, dependency of T10 |
| Status | Draft PR #22 implements operator provisioning and restart receipt recovery. Current-head CI and review pending. |
| Branch | feature/T07-quota-recovery |
| Base develop SHA | 961be0934c318e245c6f55a2fd56d1bb38d10f0c |
| Head SHA | Resolve the branch ref to obtain the current candidate SHA. |
| PR / merge SHA | [#22](https://github.com/Adhikaxx88/Nusa-AI-Organization/pull/22) / pending |
| Automated results | Prior T09 run 49070714733 succeeded for regression, gateway and identity. First corrective CI reported the fixed 18-document inventory. The registry now includes this required tracking file. At ebfe558 CI passed fake CLI/PostgreSQL recovery and IAM. The default stack caught a CLI routing regression for /service probe. The candidate preserves that entry point. Verify all three jobs at the new head. |
| Pending manual | See docs/manual-verification.md including T06-M02 and T09-M01. |
| Blockers | Gateway journal records no quota claim scope or lease binding for restart. Run and agent budget provisioning must be reachable from a trusted control-plane entry point. |
| Next task | T10 after current-head corrective CI, compatibility review and merge. |

### Design and reuse

Reuse the PostgreSQL ledger, its immutable limits and pre-dispatch lease checks. Provision explicit limits for the run and agent using a trusted operator entry point. Keep configuration authority separate from the gateway bearer. Preserve scope, request identity and lease binding in the private gateway journal. A restart must never redispatch an accepted job. A lost result remains uncertain and only trusted reconciliation evidence can resolve it. Preserve older journal entries and keep incomplete legacy claims fail-closed. Test provisioning through the production entry point, quota response after restart, replay, changed claims and legacy compatibility.

### Resume

Inspect this branch, its PR, develop and Actions before writing. Compare head and tested SHA. Confirm all dependency checks and pending manual items. Continue in order from T10 through T24. Release to main requires separate owner approval.
