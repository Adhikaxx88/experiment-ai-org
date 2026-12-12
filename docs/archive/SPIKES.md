# Foundation spikes

## T01 · Deep Agents model per subagent

**Pass.** One parent invoked the `task` tool for two named subagents. Alpha reached only `model-alpha` and beta reached only `model-beta`. Each child model ran exactly once. The parent received both identifiers in the corresponding tool messages.

From the repository root in PowerShell:

```powershell
docker run --rm --network none --mount "type=bind,src=$((Get-Location).Path)/docker/fixtures,dst=/fixtures,readonly" --entrypoint python nusa-foundation-t04-agent /fixtures/subagent_models.py
```

The image was built for reviewed T04 using the locked Deep Agents revision `65d33b2c114d0edd34ed48235e8be6654e691739` (0.7.41). Named subagent specs accept different model instances. No workaround was needed for this path.

## T02 · LiteLLM pre-call reservation

**Adverse with the tested default policy.** LiteLLM `v1.110.2` served a real proxy endpoint with a disposable Postgres-backed virtual key. The fake provider was reachable only on an internal Docker network. Each case checked the starting key spend and cap through `/key/info` and measured new provider requests separately. Fixture pricing is zero for input and USD 0.0005 per output token, with `max_tokens=100`, for a requested maximum of USD 0.05.

| Starting spend | Cap | Expected | Observed |
| --- | --- | --- | --- |
| USD 1.95 | USD 2.00 | Admit at equality | HTTP 200, one fake-provider call |
| USD 1.98 | USD 2.00 | Reject before dispatch | HTTP 200, one fake-provider call, forwarded `max_tokens=100`. Probe exited 1. |

From the repository root in PowerShell, with the reviewed T04 agent image available locally:

```powershell
$env:COMPOSE_DISABLE_ENV_FILE = '1'
docker compose -p nusa-t02-native -f docker/fixtures/budget-compose.yaml up -d --pull never --wait --wait-timeout 150
docker compose -p nusa-t02-native -f docker/fixtures/budget-compose.yaml exec -T proxy python /fixtures/budget_probe.py 1.95
docker compose -p nusa-t02-native -f docker/fixtures/budget-compose.yaml exec -T proxy python /fixtures/budget_probe.py 1.98
docker compose -p nusa-t02-native -f docker/fixtures/budget-compose.yaml down
```

In the tested image, `litellm/proxy/auth/user_api_key_auth.py` passes `general_settings.fail_closed_budget_enforcement` to the native reservation path. With strict enforcement off, `_apply_over_budget_reservation_policy` in `litellm/proxy/spend_tracking/budget_reservation.py` can lower a hold to the remaining balance. That is consistent with the observed dispatch. The same source exposes a strict branch that should reject when the full estimate does not fit. It is the smallest follow-up to validate after approval. If it fails the required cases, enforce an atomic check and reservation in a proxy pre-call callback or a wrapper shared by every model call, with reconciliation to actual cost afterward.

Testing stopped after the over-cap request was dispatched. Strict mode remains untested. T05-a and Phase 1 remain held pending Adhika's decision.

### T02 recovery · Native strict mode

**Pass in the isolated fixture.** LiteLLM `v1.110.2` ran with `general_settings.fail_closed_budget_enforcement: true`. The active Compose and model settings were unchanged.

| Case | Observable result |
| --- | --- |
| USD 1.98 spent, USD 0.05 requested, USD 2.00 cap | HTTP 422 `budget_exceeded`, reported estimate USD 0.05, zero fake-provider calls. |
| Two concurrent USD 0.05 requests on one key at USD 1.95 | The fake provider paused the first response. The second request returned HTTP 422 `budget_exceeded` at reported spend USD 2.00 while the first was still pending. Exactly one downstream call. After release, the first returned HTTP 200. |
| Settlement | The first response reported one output token. Key spend moved from USD 1.95 to USD 1.9505, the fixture's USD 0.0005 actual cost. A subsequent USD 0.0495 request on the same key returned HTTP 200, bringing the downstream count to two. This shows the original USD 0.05 hold no longer consumed capacity. |

From the repository root in PowerShell:

```powershell
$env:COMPOSE_DISABLE_ENV_FILE = '1'
$env:BUDGET_FIXTURE_CONFIG = 'budget-strict.yaml'
docker compose -p nusa-t02-strict -f docker/fixtures/budget-compose.yaml up -d --pull never --wait --wait-timeout 150
docker compose -p nusa-t02-strict -f docker/fixtures/budget-compose.yaml exec -T proxy python -u /fixtures/budget_probe.py strict
docker compose -p nusa-t02-strict -f docker/fixtures/budget-compose.yaml down
```

The strict probe exited 0. Use the native strict path for this tested configuration. The fallback guard was unnecessary. T05-a and Phase 1 remain held for PM verification.
