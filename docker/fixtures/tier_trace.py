import json
from pathlib import Path

from litellm.integrations.custom_logger import CustomLogger


TRACE = Path("/tmp/t05-fixture-traces.jsonl")


class FixtureTrace(CustomLogger):
    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        metadata = kwargs["litellm_params"]["metadata"]["fixture_trace"]
        record = {
            **metadata,
            "call_id": kwargs["litellm_call_id"],
            "cost_usd": kwargs["response_cost"],
            "model": kwargs["model"],
            "response_model": response_obj.model,
            "input_tokens": response_obj.usage.prompt_tokens,
            "output_tokens": response_obj.usage.completion_tokens,
        }
        with TRACE.open("a", encoding="utf-8") as output:
            output.write(json.dumps(record) + "\n")


recorder = FixtureTrace()
