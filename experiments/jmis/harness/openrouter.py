"""Single OpenRouter route per model; no default key, model, or fallback."""
import json
import os

from .checks import check_all
from .tasks import canonical

PROMPTS = {
    "worker": "Complete this step as a clerk. Follow only numbered rules; use only supplied inputs. "
              "Do not guess. Check drafts with the validation tool if helpful. Return the step output.",
    "verifier": "Review independently. Reject if any stated rule fails and name the unmet rule IDs. "
                "Report unstated concerns separately; they do not decide the verdict.",
    "end": "Review every step independently against its stated rules. Reject if any rule fails. "
           "Name the earliest flagged step and list unmet rule IDs. Unstated concerns do not decide the verdict.",
}
VOTE_SCHEMA = {
    "type": "object", "properties": {
        "verdict": {"enum": ["accept", "reject"]},
        "unmet_rules": {"type": "array", "items": {"type": "string"}},
        "reason": {"type": "string"}, "concerns": {"type": "array", "items": {"type": "string"}},
    }, "required": ["verdict", "unmet_rules", "reason", "concerns"], "additionalProperties": False,
}

class OpenRouter:
    def __init__(self, profiles, tool_limit, *, transport=None):
        self.profiles = profiles
        self.key = os.environ.get("OPENROUTER_API_KEY")
        self.tool_limit = tool_limit
        self.transport = transport
        if not self.key:
            raise ValueError("OPENROUTER_API_KEY must be provided privately")
        if set(profiles) != {"economy", "premium", "verifier"}:
            raise ValueError("exactly three role profiles required")
        for p in profiles.values():
            if (not all(p.get(k) for k in ("model", "host", "reasoning"))
                    or len(p["model"].split("/")) != 2 or ":" in p["model"]
                    or not p.get("served_by") or not isinstance(p.get("max_tokens"), int) or p["max_tokens"] < 1):
                raise ValueError("pin exact model, host, reasoning and output limit for each role")
        if len({p["model"].split("/")[0] for p in profiles.values()}) != 3:
            raise ValueError("model creators must differ across worker and verifier roles")

    def call(self, role, payload, checks=()):
        from langchain.agents import create_agent
        from langchain.agents.middleware import ToolCallLimitMiddleware
        from langchain.agents.structured_output import ProviderStrategy
        import httpx
        from langchain_core.tools import tool
        from langchain_openai import ChatOpenAI
        from datetime import datetime, timezone

        p = self.profiles[role]
        observed = []
        from math import isfinite

        def capture(response):
            response.read()
            response.raise_for_status()
            raw = response.json()
            req = json.loads(response.request.content)
            usage = raw.get("usage") or {}
            entry = {
                "request_id": raw.get("id"), "model": raw.get("model"), "host": raw.get("provider"),
                "input_tokens": usage.get("prompt_tokens"),
                "cached_tokens": (usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
                "output_tokens": usage.get("completion_tokens"), "cost": usage.get("cost"),
                "started_at": response.request.extensions["jmis_started_at"],
                "ended_at": datetime.now(timezone.utc).isoformat(),
                "transcript": {"messages": req["messages"], "choices": raw.get("choices")},
            }
            observed.append(entry)
            if (entry["model"] != p["model"] or entry["host"] != p["served_by"] or not entry["request_id"]
                    or type(entry["cost"]) not in (float, int) or not isfinite(entry["cost"]) or entry["cost"] < 0
                    or type(entry["input_tokens"]) is not int or type(entry["output_tokens"]) is not int):
                raise ValueError("provider telemetry/pinning unverified; run needs review")

        def timestamp(request):
            request.extensions["jmis_started_at"] = datetime.now(timezone.utc).isoformat()

        @tool
        def run_validation_checks(output: dict) -> list:
            """Validate a draft using the worker-visible checks for this step."""
            return check_all(checks, output)

        @tool
        def read_record(step: str, name: str):
            """Read one allowlisted record from the supplied step inputs."""
            contexts = payload.get("steps", [payload])
            for item in contexts:
                if item.get("step") == step and name in item["inputs"]["records"]:
                    return item["inputs"]["records"][name]
            return {"error": "record unavailable"}

        schema = payload.get("output_schema")
        template = "worker"
        if role == "verifier":
            template = "end" if "steps" in payload else "verifier"
            schema = json.loads(canonical(VOTE_SCHEMA))
            if template == "end":
                schema["properties"]["earliest_flagged_step"] = {"type": ["string", "null"]}
                schema["required"].append("earliest_flagged_step")
        schema = {"title": "step_result", **schema}
        with httpx.Client(transport=self.transport, follow_redirects=False,
                          event_hooks={"request": [timestamp], "response": [capture]}) as http:
            model = ChatOpenAI(model=p["model"], api_key=self.key, base_url="https://openrouter.ai/api/v1",
                               timeout=60, max_retries=0, max_tokens=p["max_tokens"], http_client=http,
                               use_responses_api=False,
                               extra_body={"provider": {"only": [p["host"]], "allow_fallbacks": False,
                                                       "require_parameters": True},
                                           "reasoning": {"effort": p["reasoning"]}, "usage": {"include": True}})
            agent = create_agent(model, tools=[read_record if role == "verifier" else run_validation_checks],
                                 middleware=[ToolCallLimitMiddleware(run_limit=self.tool_limit, exit_behavior="error")],
                                 system_prompt=PROMPTS[template], response_format=ProviderStrategy(schema, strict=True))
            result = agent.invoke({"messages": [{"role": "user", "content": canonical(payload)}]},
                                  config={"recursion_limit": self.tool_limit * 2 + 6})
        if not observed:
            raise ValueError("provider telemetry missing; run needs review")
        return result["structured_response"], observed
