import json
from unittest.mock import patch

import httpx
import pytest
from harness.openrouter import OpenRouter

@pytest.mark.parametrize("host,expected", [("Synthetic Host", True), ("Wrong Host", False)])
def test_pinned_request_and_raw_usage(host, expected):
    profiles = {role: {"model": f"{creator}/pinned-model", "host": "synthetic-host",
                       "served_by": "Synthetic Host", "reasoning": "low", "max_tokens": 128}
                for role, creator in [("economy", "economy-co"), ("premium", "premium-co"),
                                      ("verifier", "verifier-co")]}
    def exchange(request):
        body = json.loads(request.content)
        assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
        assert body["model"] == profiles["economy"]["model"]
        assert body["provider"] == {"only": ["synthetic-host"], "allow_fallbacks": False,
                                    "require_parameters": True}
        assert body["response_format"]["type"] == "json_schema"
        return httpx.Response(200, json={"id": "gen-fixture", "object": "chat.completion", "created": 1,
                                         "model": body["model"], "provider": host,
                                         "usage": {"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9,
                                                   "prompt_tokens_details": {"cached_tokens": 1}, "cost": 0.001},
                                         "choices": [{"index": 0, "finish_reason": "stop",
                                                      "message": {"role": "assistant", "content": '{"ok":true}'}}]})
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"],
              "additionalProperties": False}
    with patch.dict("os.environ", {"OPENROUTER_API_KEY": "fake-test-key"}):
        adapter = OpenRouter(profiles, 2, transport=httpx.MockTransport(exchange))
        if not expected:
            with pytest.raises(Exception, match="provider telemetry/pinning unverified"):
                adapter.call("economy", {"output_schema": schema})
        else:
            output, rows = adapter.call("economy", {"output_schema": schema})
            assert output == {"ok": True}
            assert rows[0]["cost"] == 0.001 and rows[0]["cached_tokens"] == 1
