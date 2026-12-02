# Foundation spikes

## T01 · Deep Agents model per subagent

**Pass.** One parent invoked the `task` tool for two named subagents. Alpha reached only `model-alpha` and beta reached only `model-beta`. Each child model ran exactly once. The parent received both identifiers in the corresponding tool messages.

From the repository root in PowerShell:

```powershell
docker run --rm --network none --mount "type=bind,src=$((Get-Location).Path)/docker/fixtures,dst=/fixtures,readonly" --entrypoint python nusa-foundation-t04-agent /fixtures/subagent_models.py
```

The image was built for reviewed T04 using the locked Deep Agents revision `65d33b2c114d0edd34ed48235e8be6654e691739` (0.7.41). Named subagent specs accept different model instances. No workaround was needed for this path.
