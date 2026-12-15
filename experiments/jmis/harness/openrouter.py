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
    def __init__(self, profiles, tool_limit):
        self.profiles = profiles
        self.key = os.environ.get("OPENROUTER_API_KEY")
        self.tool_limit = tool_limit
        if not self.key:
            raise ValueError("OPENROUTER_API_KEY must be provided privately")
        if set(profiles) != {"economy", "premium", "verifier"}:
            raise ValueError("exactly three role profiles required")
        for p in profiles.values():
            if (not all(p.get(k) for k in ("model", "host", "reasoning"))
                    or len(p["model"].split("/")) != 2 or ":" in p["model"]
                    or not isinstance(p.get("max_tokens"), int) or p["max_tokens"] < 1):
                raise ValueError("pin exact model, host, reasoning and output limit for each role")
        if len({p["model"].split("/")[0] for p in profiles.values()}) != 3:
            raise ValueError("model creators must differ across worker and verifier roles")

    def call(self, role, payload, checks=()):
        from langchain.agents import create_agent
        from langchain.agents.middleware import ToolCallLimitMiddleware
        from langchain.agents.structured_output import ProviderStrategy
        from langchain_core.callbacks import BaseCallbackHandler
        from langchain_core.tools import tool
        from langchain_openai import ChatOpenAI
        from datetime import datetime, timezone

        p = self.profiles[role]
        observed = []
        starts = {}

        class Capture(BaseCallbackHandler):
            def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs):
                starts[str(run_id)] = datetime.now(timezone.utc).isoformat()

            def on_llm_end(self, response, *, run_id, **kwargs):
                for group in response.generations:
                    for generation in group:
                        msg = generation.message
                        raw = msg.response_metadata
                        usage = raw.get("token_usage", {})
                        observed.append({
                            "model": raw.get("model_name"), "host": raw.get("provider"),
                            "input_tokens": usage.get("prompt_tokens"),
                            "cached_tokens": (usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
                            "output_tokens": usage.get("completion_tokens"), "cost": usage.get("cost"),
                            "started_at": starts.get(str(run_id)), "ended_at": datetime.now(timezone.utc).isoformat(),
                        })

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
        model = ChatOpenAI(model=p["model"], api_key=self.key, base_url="https://openrouter.ai/api/v1",
                           timeout=60, max_retries=0, max_tokens=p["max_tokens"],
                           extra_body={"provider": {"only": [p["host"]], "allow_fallbacks": False,
                                                   "require_parameters": True},
                                       "reasoning": {"effort": p["reasoning"]}, "usage": {"include": True}})
        agent = create_agent(model, tools=[read_record if role == "verifier" else run_validation_checks],
                             middleware=[ToolCallLimitMiddleware(run_limit=self.tool_limit, exit_behavior="error")],
                             system_prompt=PROMPTS[template], response_format=ProviderStrategy(schema, strict=True))
        result = agent.invoke({"messages": [{"role": "user", "content": canonical(payload)}]},
                              config={"recursion_limit": self.tool_limit * 2 + 6, "callbacks": [Capture()]})
        if not observed:
            raise ValueError("provider telemetry missing; run needs review")
        # ChatOpenAI versions can discard OpenRouter-specific cost or provider fields.
        # Do not silently report unknown host or cost as verified or zero.
        for entry in observed:
            if (entry["model"] != p["model"] or str(entry["host"]).casefold() != p["host"].casefold()
                    or entry["cost"] is None or entry["input_tokens"] is None or entry["output_tokens"] is None):
                raise ValueError("provider telemetry/pinning unverified; run needs review")
        return result["structured_response"], observed
